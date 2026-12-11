import pytest

from legacylift.models import SourceFile
from legacylift.workspace import Project, UnsafePathError


def test_write_and_read_back(tmp_path):
    p = Project(tmp_path / "svc")
    p.write(
        [
            SourceFile(path="pom.xml", content="<project/>"),
            SourceFile(path="src/test/java/X.java", content="x"),
        ]
    )
    assert [f.path for f in p.main_files()] == ["pom.xml"]
    assert [f.path for f in p.test_files()] == ["src/test/java/X.java"]


@pytest.mark.parametrize("bad", ["../escape.txt", "/etc/passwd", "a/../../b", "."])
def test_refuses_paths_outside_project(tmp_path, bad):
    p = Project(tmp_path / "svc")
    with pytest.raises(UnsafePathError):
        p.write([SourceFile(path=bad, content="x")])
