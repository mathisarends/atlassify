from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from random import uniform

import anyio
import httpx2

from .errors import InvalidArgument, NetworkError, retry_after
from .multipart import MultipartStream
from .transport import Transport


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 4
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 30
    max_retry_after_seconds: float = 60
    sleep: Callable[[float], Awaitable[None]] = anyio.sleep

    def __post_init__(self) -> None:
        if (
            self.max_attempts < 1
            or min(self.base_delay_seconds, self.max_delay_seconds) < 0
        ):
            raise InvalidArgument("Attempts must be positive and delays nonnegative")

    def delay(self, attempt: int, header: str | None = None) -> float:
        delay = retry_after(header)
        if delay is not None:
            return delay
        return uniform(
            0, min(self.max_delay_seconds, self.base_delay_seconds * 2 ** (attempt - 1))
        )

    async def send(
        self,
        transport: Transport,
        request: httpx2.Request,
        *,
        idempotent: bool | None = None,
    ) -> httpx2.Response:
        if idempotent is None:
            idempotent = request.method in {"GET", "PUT", "DELETE"}
        await _make_body_replayable(request)
        attempt = 1
        while True:
            header = None
            try:
                response = await transport.send(request)
            except httpx2.RequestError as exc:
                if not idempotent or attempt >= self.max_attempts:
                    raise NetworkError(
                        str(exc), method=request.method, url=str(request.url)
                    ) from exc
            else:
                status = response.status_code
                retryable = status == 429 or (idempotent and 500 <= status < 600)
                header = response.headers.get("Retry-After")
                worth_waiting = (
                    retry_after(header) or 0
                ) <= self.max_retry_after_seconds
                if not retryable or not worth_waiting or attempt >= self.max_attempts:
                    return response
            await self.sleep(self.delay(attempt, header))
            attempt += 1


async def _make_body_replayable(request: httpx2.Request) -> None:
    streams_from_disk = isinstance(request.stream, MultipartStream)
    if not streams_from_disk:
        await request.aread()
