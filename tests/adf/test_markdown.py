from typing import Any

import pytest
from jsonschema.protocols import Validator

from atlassify import adf

REPORT = """\
# Checkout *finding*

Users **missed `coupon`** in [the cart](https://shop.test/cart).
Second line<br>after a break.

1. Open the cart
2. Check out
   - Look for the field

> Quoted **feedback**

| Step | Result |
|------|--------|
| Pay  | ~~ok~~ failed |

```python
total = 1
```

---
"""


def test_report_structure(schema: Validator) -> None:
    data = adf.from_markdown(REPORT).model_dump()
    schema.validate(data)
    blocks = data["content"]
    assert [block["type"] for block in blocks] == [
        "heading",
        "paragraph",
        "orderedList",
        "blockquote",
        "table",
        "codeBlock",
        "rule",
    ]
    assert blocks[0]["attrs"] == {"level": 1}
    assert blocks[1]["content"] == [
        {"type": "text", "text": "Users "},
        {"type": "text", "text": "missed ", "marks": [{"type": "strong"}]},
        {"type": "text", "text": "coupon", "marks": [{"type": "code"}]},
        {"type": "text", "text": " in "},
        {
            "type": "text",
            "text": "the cart",
            "marks": [{"type": "link", "attrs": {"href": "https://shop.test/cart"}}],
        },
        {"type": "text", "text": "."},
        {"type": "text", "text": " "},
        {"type": "text", "text": "Second line"},
        {"type": "hardBreak"},
        {"type": "text", "text": "after a break."},
    ]
    second = blocks[2]["content"][1]["content"]
    assert [node["type"] for node in second] == ["paragraph", "bulletList"]
    assert blocks[4]["content"][0]["content"][0]["type"] == "tableHeader"
    assert blocks[4]["content"][1]["content"][1]["content"][0]["content"][0] == {
        "type": "text",
        "text": "ok",
        "marks": [{"type": "strike"}],
    }
    assert blocks[5] == {
        "type": "codeBlock",
        "attrs": {"language": "python"},
        "content": [{"type": "text", "text": "total = 1"}],
    }


@pytest.mark.parametrize(
    "source",
    [
        "",
        "   ",
        "*",
        "[](x)",
        "![]()",
        "- ",
        "1. \n2. ",
        "> ",
        "|a|\n|-|",
        "```\n```",
        "#",
        "<br>",
        "***",
        "[a](<>)",
        "- - nested first",
        "1) x\n   - y\n     > z\n       # h",
        "> # heading\n> > inner\n>\n> | a |\n> |---|\n> | b |",
        "~~**`x`**~~ [**`y`**](https://a.test)",
        "line\\\nbreak\n\n    indented\n\n<div>html</div>",
        "| a |\n|---|\n| ![i](https://a.test/i.png) |",
    ],
)
def test_any_markdown_yields_a_valid_document(source: str, schema: Validator) -> None:
    document = adf.from_markdown(source)
    schema.validate(document.model_dump())
    assert adf.Doc.model_validate(document.model_dump()) == document


def test_images_become_media_blocks(schema: Validator) -> None:
    source = "See ![the shot](shot.png) and ![chart](https://a.test/c.png) or ![lost](gone.png)."
    assert adf.image_sources(source) == ["shot.png", "https://a.test/c.png", "gone.png"]
    data = adf.from_markdown(
        source, media={"shot.png": adf.media("file-1")}
    ).model_dump()
    schema.validate(data)
    text, shot, chart = data["content"]
    assert "".join(node["text"] for node in text["content"]) == "See  and  or lost."
    assert shot["content"] == [
        {"type": "media", "attrs": {"type": "file", "id": "file-1", "collection": ""}}
    ]
    assert chart["content"][0]["attrs"] == {
        "type": "external",
        "url": "https://a.test/c.png",
        "alt": "chart",
    }


def test_registered_image_keeps_its_layout_and_uses_alt_text_inside_a_heading() -> None:
    figure = adf.media("file-1", collection="contentId-42", alt="Uploaded chart")
    figure.attrs.layout = "wide"
    source = "# ![Overview](chart.png)\n\n**See ![chart](chart.png)**"
    document = adf.from_markdown(source, media={"chart.png": figure})
    assert document == adf.doc(adf.h(1, "Overview"), adf.p(adf.b("See ")), figure)


def test_repeated_images_have_independent_layouts() -> None:
    figure = adf.media("file-1")
    document = adf.from_markdown(
        "![](chart.png) ![](chart.png)", media={"chart.png": figure}
    )
    first, second = [
        node for node in document.content if isinstance(node, adf.MediaSingle)
    ]
    first.attrs.layout = "wide"
    assert second.attrs.layout == "center"
    assert figure.attrs.layout == "center"


def test_unsupported_nesting_degrades_to_text() -> None:
    data: dict[str, Any] = adf.from_markdown("- # Title\n  > quote").model_dump()
    item = data["content"][0]["content"][0]
    assert item["content"] == [
        {"type": "paragraph", "content": [{"type": "text", "text": "Title"}]},
        {"type": "paragraph", "content": [{"type": "text", "text": "quote"}]},
    ]
