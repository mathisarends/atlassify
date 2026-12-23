import pytest
from pydantic import JsonValue

from atlassify import adf

MARKDOWN = """\
# Checkout *finding*

Users **missed** `coupon` in [the *cart*](https://shop.test/cart).

1. Open the cart
2. Check out
   - Look for the field
   ```sh
   pay
   ```

> Quoted feedback

| Step | Result |
| --- | --- |
| Pay | ~~ok~~ failed |

---

![chart](https://a.test/c.png)"""


def test_markdown_survives_a_round_trip() -> None:
    assert adf.to_markdown(adf.from_markdown(MARKDOWN)) == MARKDOWN


def test_builder_nodes() -> None:
    document = adf.doc(
        adf.panel("warning", adf.p("Careful")),
        adf.expand("Details", adf.p("Hidden"), adf.table(adf.tr("a", "b"))),
        adf.p(
            adf.status("New"), " ", adf.mention("1", "@Ann"), adf.hard_break(), "next"
        ),
        adf.media("file-1", alt="shot"),
    )
    assert adf.to_markdown(document) == "\n\n".join(
        [
            "> [!WARNING]\n> Careful",
            "**Details**\n\nHidden\n\n|  |  |\n| --- | --- |\n| a | b |",
            "[New] @Ann\nnext",
            "![shot](attachment:file-1)",
        ]
    )


def test_models_and_json_render_identically_with_zero_start_and_optional_attributes() -> (
    None
):
    document = adf.doc(adf.ol("Zero", "One", start=0), adf.code_block("pass"))
    expected = "0. Zero\n1. One\n\n```\npass\n```"
    assert adf.to_markdown(document) == expected
    assert adf.to_markdown(document.model_dump()) == expected


@pytest.mark.parametrize(("level", "prefix"), [(-1, "#"), ("3", "###"), (9, "######")])
def test_heading_levels_and_line_breaks(level: int | str, prefix: str) -> None:
    document: dict[str, JsonValue] = {
        "content": [
            {
                "type": "heading",
                "attrs": {"level": level},
                "content": [
                    {"type": "text", "text": "Release"},
                    {"type": "hardBreak"},
                    {"type": "text", "text": "notes"},
                ],
            }
        ]
    }
    assert adf.to_markdown(document) == f"{prefix} Release notes"


def test_malformed_children_do_not_hide_readable_siblings() -> None:
    document: dict[str, JsonValue] = {
        "content": [
            None,
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "marks": None, "text": "Before"},
                    {"type": "extension", "attrs": None, "content": "invalid"},
                    {"type": "text", "text": " after"},
                ],
            },
        ]
    }
    assert adf.to_markdown(document) == "Before after"


def test_invalid_heading_and_list_attributes_keep_their_text() -> None:
    document: dict[str, JsonValue] = {
        "type": "doc",
        "content": [
            {
                "type": "heading",
                "attrs": {"level": "high"},
                "content": [{"type": "text", "text": "Steps"}],
            },
            {
                "type": "orderedList",
                "attrs": {"order": None},
                "content": [
                    {"type": "listItem", "content": [{"type": "text", "text": "Test"}]},
                ],
            },
        ],
    }
    assert adf.to_markdown(document) == "# Steps\n\n1. Test"


def test_nodes_without_a_model_keep_their_text() -> None:
    document: dict[str, JsonValue] = {
        "type": "doc",
        "content": [
            {
                "type": "taskList",
                "content": [
                    {
                        "type": "taskItem",
                        "attrs": {"state": "DONE"},
                        "content": [{"type": "text", "text": "ship"}],
                    },
                    {
                        "type": "taskItem",
                        "attrs": {"state": "TODO"},
                        "content": [{"type": "text", "text": "verify"}],
                    },
                ],
            },
            {
                "type": "paragraph",
                "content": [
                    {"type": "emoji", "attrs": {"shortName": ":tada:"}},
                    {"type": "date", "attrs": {"timestamp": "1700000000000"}},
                    {"type": "inlineCard", "attrs": {"url": "https://a.test"}},
                    {"type": "date", "attrs": {"timestamp": "soon"}},
                ],
            },
            {
                "type": "layoutSection",
                "content": [
                    {
                        "type": "layoutColumn",
                        "content": [
                            {
                                "type": "paragraph",
                                "content": [{"type": "text", "text": "column"}],
                            }
                        ],
                    }
                ],
            },
        ],
    }
    assert adf.to_markdown(document) == "\n\n".join(
        ["- [x] ship\n- [ ] verify", ":tada:2023-11-14https://a.testsoon", "column"]
    )
    assert adf.to_markdown(None) == ""
