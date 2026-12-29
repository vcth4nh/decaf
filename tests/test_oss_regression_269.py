from pathlib import Path

import pytest

from decaf.scanner import copy_class_tree


@pytest.mark.parametrize("kind", ["directory", "dangling link"])
def test_copy_class_tree_ignores_non_files(tmp_path: Path, kind: str):
    src = tmp_path / "src"
    dest = tmp_path / "dest"
    package = src / "p"
    package.mkdir(parents=True)
    other = package / "Old.class"
    if kind == "directory":
        other.mkdir()
    else:
        other.symlink_to("Gone.class")
    (package / "Valid.class").write_bytes(b"class data")

    try:
        count = copy_class_tree(src, dest)
    except (IsADirectoryError, FileNotFoundError) as exc:
        raise AssertionError(f"A {kind} must not interrupt the class copy") from exc

    assert count == 1
    assert list((dest / "p").iterdir()) == [dest / "p" / "Valid.class"]
    assert (dest / "p" / "Valid.class").read_bytes() == b"class data"
