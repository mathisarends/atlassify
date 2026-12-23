from collections.abc import Callable

import pytest
from pydantic import ValidationError

from atlassify import adf as a
from atlassify.adf import nodes as n


@pytest.mark.parametrize(
    "make",
    [
        lambda: a.h(0, "bad"),
        lambda: a.h(7, "bad"),
        lambda: a.table(),
        lambda: a.ul(),
        lambda: a.text(""),
        lambda: n.CodeBlock(content=[a.b("bad")]),
        lambda: a.Doc.model_validate(
            {
                "type": "doc",
                "version": 1,
                "content": [
                    {"type": "paragraph", "content": [{"type": "table", "content": []}]}
                ],
            }
        ),
        lambda: n.Text.model_validate({"type": "text", "text": "x", "extra": False}),
    ],
)
def test_invalid_structure(make: Callable[[], object]) -> None:
    with pytest.raises(ValidationError):
        make()
