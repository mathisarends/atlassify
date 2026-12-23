from collections.abc import Mapping, Sequence
from typing import Any, Self, TypeGuard

from pydantic import (
    BaseModel,
    ConfigDict,
    ModelWrapValidatorHandler,
    PrivateAttr,
    model_validator,
)
from pydantic.alias_generators import to_camel


def is_json_object(value: object) -> TypeGuard[Mapping[object, object]]:
    return isinstance(value, dict)


def is_json_array(value: object) -> TypeGuard[Sequence[object]]:
    return isinstance(value, list)


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResponseModel(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        alias_generator=to_camel,
        validate_by_name=True,
        coerce_numbers_to_str=True,
    )
    _raw: dict[str, Any] = PrivateAttr(default_factory=dict)

    @model_validator(mode="wrap")
    @classmethod
    def _capture(cls, data: object, handler: ModelWrapValidatorHandler[Self]) -> Self:
        model = handler(data)
        if isinstance(data, dict):
            model._raw = data.copy()
        return model

    @property
    # smelt: ignore-next[typing/untyped-dict-return] -- The response as sent.
    def raw(self) -> dict[str, Any]:
        return self._raw
