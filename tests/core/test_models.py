from atlassify.core import ResponseModel


class Revision(ResponseModel):
    version_id: str


def test_response_retains_unmodeled_fields_separately() -> None:
    data = {"versionId": 42, "extraField": "original"}
    revision = Revision.model_validate(data)
    data["extraField"] = "changed"
    assert revision.model_dump() == {"version_id": "42"}
    assert revision.raw == {"versionId": 42, "extraField": "original"}
