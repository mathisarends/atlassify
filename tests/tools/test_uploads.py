from pathlib import Path

import pytest

from atlassify.tools import DirectoryUploads

pytestmark = pytest.mark.anyio


@pytest.fixture
def outside(files: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    (files / "nested").mkdir()
    (files.parent / "secret.txt").write_text("token", encoding="utf-8")
    secret = tmp_path_factory.mktemp("other") / "secret.txt"
    secret.write_text("token", encoding="utf-8")
    return secret


async def test_files_inside_the_directory_resolve(files: Path) -> None:
    upload = await DirectoryUploads(files)("shot.png")
    assert upload.filename == "shot.png"
    assert upload.content == (files / "shot.png").resolve()


@pytest.mark.parametrize("name", ["../secret.txt", "missing.png", ".", "nested"])
@pytest.mark.usefixtures("outside")
async def test_everything_else_is_refused(files: Path, name: str) -> None:
    with pytest.raises(ValueError, match="No uploadable file"):
        await DirectoryUploads(files)(name)


async def test_absolute_paths_outside_are_refused(files: Path, outside: Path) -> None:
    with pytest.raises(ValueError, match="No uploadable file"):
        await DirectoryUploads(files)(str(outside))
