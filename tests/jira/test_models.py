import pytest
from pydantic import ValidationError

from atlassify import adf
from atlassify.jira import (
    Comment,
    FieldMeta,
    IssueCreate,
    IssueFields,
    IssueUpdate,
    Transition,
)


def test_custom_fields_keep_json_and_documents_distinct() -> None:
    document = adf.doc(adf.p("Checkout"))
    issue = IssueCreate(
        project="SHOP",
        issue_type="Bug",
        summary="Coupon",
        custom_fields={
            "Details": document,
            "Metadata": {"content": []},
            "Values": [False, 0, None],
        },
    )
    assert issue.custom_fields["Details"] == document
    assert issue.model_dump()["custom_fields"] == {
        "Details": document.model_dump(),
        "Metadata": {"content": []},
        "Values": [False, 0, None],
    }


def test_custom_fields_reject_non_json_values() -> None:
    with pytest.raises(ValidationError, match=r"custom_fields\.Severity"):
        IssueUpdate.model_validate({"custom_fields": {"Severity": object()}})


def test_incoming_documents_fall_back_to_json_only_for_unsupported_nodes() -> None:
    known = adf.doc(adf.p("Checkout"))
    comment = Comment.model_validate({"id": "23", "body": known.model_dump()})
    assert comment.body == known

    extended: dict[str, object] = {
        "type": "doc",
        "version": 1,
        "content": [{"type": "taskList", "content": []}],
    }
    fields = IssueFields.model_validate({"description": extended})
    assert fields.description == extended


def test_option_labels() -> None:
    meta = FieldMeta.model_validate(
        {
            "fieldId": "customfield_1",
            "name": "Severity",
            "allowedValues": [
                {"id": "2", "value": "High"},
                {"id": "3", "name": "Low"},
                "Plain",
            ],
        }
    )
    assert meta.options == ["High", "Low", "Plain"]
    assert (
        FieldMeta.model_validate({"fieldId": "summary", "name": "Summary"}).options
        == []
    )


@pytest.mark.parametrize(
    ("wanted", "matches"),
    [("31", True), ("start progress", True), ("In Progress", True), ("Done", False)],
)
def test_transition_reference(wanted: str, *, matches: bool) -> None:
    transition = Transition.model_validate(
        {"id": "31", "name": "Start progress", "to": {"name": "In Progress", "id": "3"}}
    )
    assert transition.status == "In Progress"
    assert transition.answers(wanted) is matches


def test_transition_without_target_status() -> None:
    assert Transition.model_validate({"id": "5", "name": "Resolve"}).status == "Resolve"
