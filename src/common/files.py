"""Internal file-system utilities."""

import os
import logging
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


def prepare_text_file(path: Path, content: str) -> Path:
    """Write and close a temporary file beside the destination."""
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
            temp_file.write(content)
            temp_file.flush()
        return temp_path
    except BaseException:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove temporary file %s", temp_path, exc_info=True)
        raise


def atomic_write_text(path: Path, content: str) -> None:
    """Write text via a same-directory temporary file and atomic replacement."""
    temp_path = prepare_text_file(path, content)
    try:
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)
