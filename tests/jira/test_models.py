import pytest

from atlassify.jira import FieldMeta, Transition


def test_option_labels() -> None:
    meta = FieldMeta.model_validate(
        {
            "fieldId": "customfield_1",
            "name": "Severity",
            "allowedValues": [{"id": "2", "value": "High"}, {"id": "3", "name": "Low"}, "Plain"],
        }
    )
    assert meta.options == ["High", "Low", "Plain"]
    assert FieldMeta.model_validate({"fieldId": "summary", "name": "Summary"}).options == []


@pytest.mark.parametrize(
    ("wanted", "matches"),
    [("31", True), ("start progress", True), ("In Progress", True), ("Done", False)],
)
def test_transition_reference(wanted: str, matches: bool) -> None:
    transition = Transition.model_validate(
        {"id": "31", "name": "Start progress", "to": {"name": "In Progress", "id": "3"}}
    )
    assert transition.status == "In Progress"
    assert transition.answers(wanted) is matches


def test_transition_without_target_status() -> None:
    assert Transition.model_validate({"id": "5", "name": "Resolve"}).status == "Resolve"
