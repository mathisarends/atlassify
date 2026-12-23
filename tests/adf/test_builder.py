import json

import pytest
from jsonschema.protocols import Validator

from atlassify import adf as a
from atlassify.adf import nodes as n


def test_all_nodes(schema: Validator) -> None:
    document = a.doc(
        a.panel("warning", a.p(a.b("Severity"), " — high")),
        a.h(2, "Steps"),
        a.ul("Open checkout", a.li("Pay", a.ol("Card", "Cash", start=2))),
        a.p(
            a.status("New", color="blue"),
            " ",
            a.link("Report", "https://example.org"),
            a.hard_break(),
            a.mention("abc", "@Dev"),
            a.mention("acct"),
        ),
        a.p(a.inline_card("https://example.org")),
        a.p(
            a.em("one"),
            a.strike("two"),
            a.underline("three"),
            a.code("four"),
            a.text("five", n.Strong(), n.Em()),
        ),
        a.rule(),
        a.blockquote(a.p("Quote")),
        a.code_block("x = 1", "python"),
        a.code_block(""),
        a.expand(
            "Details", a.table(a.tr(a.th("A"), a.th("B")), a.tr("1", a.td(a.p("2"))))
        ),
        a.p(""),
    )
    data = document.model_dump()
    schema.validate(data)
    assert data == json.loads(document.to_json_string())
    assert a.Doc.model_validate(data) == document
    assert data["content"][0]["attrs"] == {"panelType": "warning"}
    assert data["content"][2]["content"][0]["content"][0]["content"] == [
        {"type": "text", "text": "Open checkout"}
    ]
    assert data["content"][-1] == {"type": "paragraph", "content": []}


@pytest.mark.parametrize("kind", ["info", "note", "warning", "error", "success"])
def test_panels(schema: Validator, kind: n.PanelType) -> None:
    document = a.doc(a.panel(kind, a.p("text"))).model_dump()
    schema.validate(document)
    assert document["content"][0]["attrs"]["panelType"] == kind


def test_media_blocks(schema: Validator) -> None:
    document = a.doc(
        a.media("file-1", collection="contentId-12", alt="Checkout"),
        a.ul(a.li("Step", a.image("https://example.org/a.png"))),
    )
    data = document.model_dump()
    schema.validate(data)
    assert a.Doc.model_validate(data) == document
    assert data["content"][0] == {
        "type": "mediaSingle",
        "attrs": {"layout": "center"},
        "content": [
            {
                "type": "media",
                "attrs": {
                    "type": "file",
                    "id": "file-1",
                    "collection": "contentId-12",
                    "alt": "Checkout",
                },
            }
        ],
    }
