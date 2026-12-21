import errno
import struct
import zipfile
from pathlib import Path

import pytest

import decaf.scanner as scanner
from decaf.pipeline import MergeWriter, _resource_members, produced_stems

from decaf.scanner import (
    Artifact,
    ArtifactKind,
    ScanError,
    classify_counted,
    classify_zip,
    copy_class_tree,
    find_nested_archives,
    outer_stem,
    safe_extract_zip,
    scan_counted,
    scan_input,
)


def test_outer_stem_needs_the_outer_class_file():
    """#106: a class is inner only when the class file of its outer name exists."""
    stems = {
        "p/A", "p/A$B", "p/A$B$C", "p/$Util", "p/$Util$In", "p/$Gson$Types", "p/$Gson$Types$Impl",
        "p/Gone$In", "p/Gone$In$Deep", "q/A$B",
    }
    assert outer_stem("p/A$B", stems) == "p/A"
    assert outer_stem("p/A$B$C", stems) == "p/A"  # the top-level class, not the nearest outer
    assert outer_stem("p/$Util$In", stems) == "p/$Util"
    assert outer_stem("p/$Gson$Types$Impl", stems) == "p/$Gson$Types"
    assert outer_stem("p/Gone$In$Deep", stems) == "p/Gone$In"  # the inner class of an orphan
    for top in ("p/A", "p/$Util", "p/$Gson$Types", "p/Gone$In", "q/A$B"):
        assert outer_stem(top, stems) is None


def test_classify_archive(make_jar):
    jar = make_jar("a.jar", {"com/x/A.class": b"\xca\xfe\xba\xbe"})
    assert classify_zip(jar) == ArtifactKind.ARCHIVE


def test_classify_sources_jar(make_jar):
    jar = make_jar("a-sources.jar", {"com/x/A.java": "class A {}"})
    assert classify_zip(jar) == ArtifactKind.SOURCES_JAR


def test_classify_resource_only(make_jar):
    jar = make_jar("r.jar", {"META-INF/MANIFEST.MF": "Manifest-Version: 1.0\n"})
    assert classify_zip(jar) == ArtifactKind.RESOURCE_ONLY


def test_classify_kotlin_sources_jar(make_jar):
    jar = make_jar("a-sources.jar", {"com/x/A.kt": "fun a() {}"})
    assert classify_zip(jar) == ArtifactKind.SOURCES_JAR


def test_classify_kotlin_with_classes_is_archive(make_jar):
    jar = make_jar("a.jar", {"com/x/A.class": b"\xca\xfe\xba\xbe", "com/x/A.kt": "fun a() {}"})
    assert classify_zip(jar) == ArtifactKind.ARCHIVE


def test_classify_corrupt(tmp_path: Path):
    bad = tmp_path / "bad.jar"
    bad.write_bytes(b"this is not a zip")
    assert classify_zip(bad) == ArtifactKind.CORRUPT


def test_scan_directory(make_jar, tmp_path: Path):
    make_jar("libs/a.jar", {"A.class": b"x"})
    make_jar("b.war", {"WEB-INF/classes/B.class": b"x"})
    (tmp_path / "loose/com/x").mkdir(parents=True)
    (tmp_path / "loose/com/x/C.class").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("ignore me")

    arts = scan_input(tmp_path)
    rels = [(a.rel, a.kind) for a in arts]
    assert rels == [
        ("b.war", ArtifactKind.ARCHIVE),
        ("libs/a.jar", ArtifactKind.ARCHIVE),
        ("_classes", ArtifactKind.CLASS_TREE),
    ]
    assert arts[-1].path == tmp_path


def test_scan_single_archive(make_jar):
    jar = make_jar("one.jar", {"A.class": b"x"})
    arts = scan_input(jar)
    assert [(a.rel, a.kind) for a in arts] == [("one.jar", ArtifactKind.ARCHIVE)]


def test_scan_single_non_archive(tmp_path: Path):
    f = tmp_path / "x.txt"
    f.write_text("hi")
    with pytest.raises(ScanError):
        scan_input(f)


def test_find_nested_archives():
    names = ["WEB-INF/lib/dep.jar", "WEB-INF/classes/A.class", "sub/inner.aar", "dir.jar/"]
    assert find_nested_archives(names) == ["WEB-INF/lib/dep.jar", "sub/inner.aar"]


def test_safe_extract_skips_traversal(make_jar, tmp_path: Path):
    jar = make_jar("evil.jar", {"ok.java": "class A {}", "../escape.java": "bad"})
    dest = tmp_path / "out"
    count = safe_extract_zip(jar, dest, suffixes=(".java",))
    assert count == 1
    assert (dest / "ok.java").is_file()
    assert not (tmp_path / "escape.java").exists()


@pytest.mark.parametrize("name", [
    "A.class", "p/A.class", "p/q/", "a//b", ".", "./A.class", "p/.x", "p/..x", "p/x..", "p/a b", "p\\A.class",
    "p/C:/A.class", "p/ .x",
    "ab:c", "a.b:c.xml", "p/C:x", "abc:/x",  # a colon that is not a drive: a file name character
])
def test_stays_inside_keeps_a_name_below_its_folder(name):
    assert scanner.stays_inside(name)


@pytest.mark.parametrize("name", [
    "",  # an empty name
    "/A.class", "\\A.class", "//host/A.class", "\\\\host\\A.class",  # absolute
    "C:A.class", "C:/A.class", "c:\\A.class", "p:/A.class",  # a drive
    "C:x", "C:", "1:x", "C:\\x", "c:/x",  # the drive form: one character, then a colon, at the start (ntpath)
    "..", "../A.class", "p/../../A.class", "p\\..\\..\\A.class", "p/..",  # a .. part, also with a backslash
    "p/.../A.class", "p/.. /A.class", "p/. ./A.class", "p/ ../A.class",  # Windows drops the dots and spaces at the end
    "p/A\0.class", "\0",  # a NUL character
])
def test_stays_inside_refuses_a_name_that_can_leave_its_folder(name):
    assert not scanner.stays_inside(name)


def test_safe_extract_members_filter(make_jar, tmp_path: Path):
    jar = make_jar("d.zip", {"tool.jar": b"j", "README": b"r"})
    dest = tmp_path / "out"
    assert safe_extract_zip(jar, dest, members=["tool.jar"]) == 1
    assert (dest / "tool.jar").read_bytes() == b"j"


def test_copy_class_tree(tmp_path: Path):
    src = tmp_path / "src"
    (src / "com/x").mkdir(parents=True)
    (src / "com/x/A.class").write_bytes(b"a")
    (src / "com/x/notes.txt").write_text("skip")
    dest = tmp_path / "dst"
    assert copy_class_tree(src, dest) == 1
    assert (dest / "com/x/A.class").read_bytes() == b"a"
    assert not (dest / "com/x/notes.txt").exists()


def test_scan_counted_nested_names(make_jar, tmp_path: Path):
    inner = make_jar("dep.jar", {"com/d/D.class": b"d"})
    make_jar(
        "app.war",
        {
            "WEB-INF/classes/W.class": b"w",
            "WEB-INF/lib/dep.jar": inner.read_bytes(),
            "WEB-INF/web.xml": b"<web/>",
        },
        base=tmp_path / "in",
    )
    make_jar("libs/plain.jar", {"com/x/A.class": b"x"}, base=tmp_path / "in")
    arts, counts = scan_counted(tmp_path / "in")
    assert [(a.rel, a.kind) for a in arts] == [
        ("app.war", ArtifactKind.ARCHIVE),
        ("libs/plain.jar", ArtifactKind.ARCHIVE),
    ]
    assert counts == {"app.war": 1, "libs/plain.jar": 0}


def test_scan_counted_resource_only_war_counted(make_jar, tmp_path: Path):
    inner = make_jar("dep.jar", {"com/d/D.class": b"d"})
    make_jar("only-libs.war", {"WEB-INF/lib/dep.jar": inner.read_bytes()}, base=tmp_path / "in")
    arts, counts = scan_counted(tmp_path / "in")
    assert [(a.rel, a.kind) for a in arts] == [("only-libs.war", ArtifactKind.RESOURCE_ONLY)]
    assert counts == {"only-libs.war": 1}


def test_scan_counted_counts_one_nested_archive_for_two_entries_of_one_name(make_jar, tmp_path: Path):
    """Review low item: the pipeline gives two entries of one name one row, so the scan counts one."""
    import warnings

    inner = make_jar("dep.jar", {"com/d/D.class": b"d"}).read_bytes()
    (tmp_path / "in").mkdir()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # zipfile warns about the duplicate name
        with zipfile.ZipFile(tmp_path / "in/app.war", "w") as zf:
            zf.writestr("WEB-INF/classes/W.class", b"w")
            zf.writestr("WEB-INF/lib/dep.jar", inner)
            zf.writestr("WEB-INF/lib/dep.jar", inner)
    _, counts = scan_counted(tmp_path / "in")
    assert counts == {"app.war": 1}


def test_scan_counted_counts_sources_and_skips_corrupt(make_jar, tmp_path: Path):
    make_jar(
        "lib-sources.jar",
        {"A.java": "class A {}", "vendor/tool.jar": b"z"},
        base=tmp_path / "in",
    )
    (tmp_path / "in" / "bad.jar").write_bytes(b"not a zip")
    arts, counts = scan_counted(tmp_path / "in")
    kinds = {a.rel: a.kind for a in arts}
    assert kinds["bad.jar"] == ArtifactKind.CORRUPT
    assert kinds["lib-sources.jar"] == ArtifactKind.SOURCES_JAR
    assert counts == {"lib-sources.jar": 1}  # a sources jar can hold jars too (#110)


def test_scan_counted_single_file(make_jar):
    inner = make_jar("dep.jar", {"com/d/D.class": b"d"})
    war = make_jar("one.war", {"WEB-INF/lib/dep.jar": inner.read_bytes()})
    arts, counts = scan_counted(war)
    assert [(a.rel, a.kind) for a in arts] == [("one.war", ArtifactKind.RESOURCE_ONLY)]
    assert counts == {"one.war": 1}


def test_scan_input_delegates_to_scan_counted(make_jar, tmp_path: Path):
    make_jar("a.jar", {"A.class": b"x"}, base=tmp_path / "in")
    assert scan_input(tmp_path / "in") == scan_counted(tmp_path / "in")[0]


def test_classify_counted_counts_class_entries(make_jar):
    jar = make_jar("a.jar", {"com/A.class": b"x", "com/B$1.class": b"y", "r.txt": b"z"})
    assert classify_counted(jar) == (ArtifactKind.ARCHIVE, 2)


def test_classify_counted_corrupt_is_zero(tmp_path):
    bad = tmp_path / "bad.jar"
    bad.write_bytes(b"not a zip")
    assert classify_counted(bad) == (ArtifactKind.CORRUPT, 0)


def test_scan_counted_populates_artifact_classes(make_jar, tmp_path):
    input_dir = tmp_path / "in"
    make_jar("a.jar", {"com/A.class": b"x", "com/B.class": b"y"}, base=input_dir)
    (input_dir / "C.class").write_bytes(b"c")
    artifacts, _ = scan_counted(input_dir)
    by_rel = {a.rel: a for a in artifacts}
    assert by_rel["a.jar"].classes == 2
    assert by_rel["_classes"].kind is ArtifactKind.CLASS_TREE
    assert by_rel["_classes"].classes == 1


def _bad_name_jar(path: Path) -> Path:
    """A jar whose entry name has the UTF-8 flag but bytes that are no UTF-8."""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("a.class", b"x")
    raw = bytearray(path.read_bytes())
    cd = raw.rfind(b"PK\x01\x02")
    raw[cd + 8:cd + 10] = struct.pack("<H", 0x800)
    raw[cd + 46] = 0xFF
    path.write_bytes(bytes(raw))
    return path


def test_scan_marks_an_archive_with_a_bad_entry_name_corrupt(make_jar, tmp_path: Path):
    """#109: one bad entry name must not stop the scan of the other archives."""
    (tmp_path / "in").mkdir()
    _bad_name_jar(tmp_path / "in/bad.jar")
    make_jar("good.jar", {"A.class": b"x"}, base=tmp_path / "in")
    artifacts, _ = scan_counted(tmp_path / "in")
    assert [(a.rel, a.kind) for a in artifacts] == [("bad.jar", ArtifactKind.CORRUPT), ("good.jar", ArtifactKind.ARCHIVE)]


def test_safe_extract_zip_skips_a_damaged_entry(make_damaged_jar, tmp_path: Path):
    """#109: a damaged entry costs only that entry; its name goes to failed."""
    jar = make_damaged_jar("d.jar", {"a.txt": "a" * 100, "b.txt": "b" * 100}, damaged=("a.txt",))
    failed: list[str] = []
    assert safe_extract_zip(jar, tmp_path / "out", failed=failed) == 1
    assert failed == ["a.txt"]
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["b.txt"]


@pytest.mark.parametrize(
    "damaged, failed_names, on_disk",
    [
        ((0,), [], "last"),  # review A4: the good last copy is the file, as Java reads it
        ((1,), ["A.java"], None),
        ((0, 1), ["A.java"], None),  # one name, so one damaged name
    ],
    ids=["first-damaged", "last-damaged", "both-damaged"],
)
def test_safe_extract_zip_judges_a_name_by_its_last_copy(tmp_path: Path, damaged, failed_names, on_disk):
    import warnings

    jar = tmp_path / "d.jar"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # zipfile warns about the duplicate name
        with zipfile.ZipFile(jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("A.java", "first" * 20)
            zf.writestr("A.java", "last" * 20)
    with zipfile.ZipFile(jar) as zf:
        offsets = [i.header_offset for i in zf.infolist()]
    for n in damaged:
        with open(jar, "r+b") as f:  # an invalid deflate block at the start of the copy
            f.seek(offsets[n] + 26)
            name_len, extra_len = struct.unpack("<HH", f.read(4))
            f.seek(offsets[n] + 30 + name_len + extra_len)
            f.write(b"\xff")
    failed: list[str] = []
    safe_extract_zip(jar, tmp_path / "out", failed=failed)
    assert failed == failed_names
    target = tmp_path / "out/A.java"
    assert (target.read_text() if target.exists() else None) == (None if on_disk is None else on_disk * 20)


def test_safe_extract_zip_raises_a_disk_error(make_jar, tmp_path: Path, monkeypatch):
    """A full disk is no damage of the archive: the extraction stops."""
    jar = make_jar("j.jar", {"a.txt": "a"})

    def full(src, out):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(scanner.shutil, "copyfileobj", full)
    with pytest.raises(OSError):
        safe_extract_zip(jar, tmp_path / "out", failed=[])


@pytest.mark.parametrize("suffix", [".JAVA", ".Kt"])
def test_mixed_case_source_suffixes(tmp_path: Path, suffix: str):
    archive = tmp_path / "sources.jar"
    name = f"p/Example{suffix}"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(name, "class Example {}")
        zf.writestr("notes.txt", "notes")

    assert classify_zip(archive) == ArtifactKind.SOURCES_JAR
    assert _resource_members(archive, include_sources=False) == ["notes.txt"]
    assert _resource_members(archive, include_sources=True) == [name, "notes.txt"]
    dest = tmp_path / "src"
    safe_extract_zip(archive, dest)
    assert produced_stems(dest) == {"p/Example"}

    merged = tmp_path / "merged"
    count, collisions = MergeWriter(merged).add_tree(dest, archive.name, published=True)
    assert count == 1 and not collisions
    assert (merged / name).read_text() == "class Example {}"
