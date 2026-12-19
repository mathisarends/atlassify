from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from random import uniform

import anyio
import httpx2

from .errors import NetworkError, retry_after
from .multipart import MultipartStream
from .transport import Transport


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Configure retry attempts and backoff. Both delays are in seconds."""

    max_attempts: int = 4
    # smelt: ignore-next[modeling/implicit-duration-unit] -- Public keyword in seconds.
    base_delay: float = 0.5
    # smelt: ignore-next[modeling/implicit-duration-unit] -- Public keyword in seconds.
    max_delay: float = 30
    max_retry_after: float = 60
    sleep: Callable[[float], Awaitable[None]] = anyio.sleep

    def __post_init__(self) -> None:
        if self.max_attempts < 1 or min(self.base_delay, self.max_delay) < 0:
            raise ValueError("Attempts must be positive and delays nonnegative")

    def delay(self, attempt: int, header: str | None = None) -> float:
        delay = retry_after(header)
        if delay is not None:
            return delay
        return uniform(0, min(self.max_delay, self.base_delay * 2 ** (attempt - 1)))

    async def send(
        self, transport: Transport, request: httpx2.Request, *, idempotent: bool | None = None
    ) -> httpx2.Response:
        if idempotent is None:
            idempotent = request.method in {"GET", "PUT", "DELETE"}
        # Buffer once so a 429 or OAuth retry can replay the body. Uploads replay from disk.
        if not isinstance(request.stream, MultipartStream):
            await request.aread()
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
                # A caller waiting on a tool call is better served by RateLimited than a long sleep.
                patient = (retry_after(header) or 0) <= self.max_retry_after
                if not retryable or not patient or attempt >= self.max_attempts:
                    return response
            await self.sleep(self.delay(attempt, header))
            attempt += 1
