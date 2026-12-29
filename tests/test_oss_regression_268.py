from pathlib import Path
from zipfile import ZipFile

from decaf.scanner import safe_extract_zip


def test_extract_continues_after_overlong_class_paths(tmp_path: Path):
    jar = tmp_path / "long.jar"
    dest = tmp_path / "out"
    long_dir = "a" * 300 + "/A.class"
    long_file = "b" * 300 + ".class"
    with ZipFile(jar, "w") as archive:
        archive.writestr(long_dir, b"A")
        archive.writestr(long_file, b"B")
        archive.writestr("C.class", b"C")

    failed = []
    error = None
    try:
        count = safe_extract_zip(jar, dest, failed=failed)
    except OSError as exc:
        error = exc

    assert error is None
    assert failed == [long_dir, long_file]
    assert count == 1
    assert (dest / "C.class").read_bytes() == b"C"
