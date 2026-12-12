from pathlib import Path

import anyio

from ..core import Upload


class DirectoryUploads:
    """Resolve attachment names to files inside one directory and never outside it.

    An agent chooses the names, so the directory is the boundary of what it can send to a
    customer's site. Point it at a per-run folder of screenshots and recordings.
    """

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)

    async def __call__(self, reference: str) -> Upload:
        directory = anyio.Path(self._root)
        root = await directory.resolve()
        path = await (root / reference).resolve()
        if not path.is_relative_to(root) or not await path.is_file():
            raise ValueError(f"No uploadable file named {reference!r}")
        return Upload.from_path(Path(path))
