from atlassify.core import API

from .models import User


class UsersResource:
    def __init__(self, api: API) -> None:
        self._api = api

    async def myself(self) -> User:
        response = await self._api.request("GET", "/rest/api/3/myself")
        return User.model_validate(response.json())

    async def assignable(
        self, project: str, query: str = "", *, limit: int = 20
    ) -> list[User]:
        params: dict[str, str | int] = {
            "project": project,
            "query": query,
            "maxResults": limit,
        }
        response = await self._api.request(
            "GET", "/rest/api/3/user/assignable/search", params=params
        )
        return [User.model_validate(item) for item in response.json()]
