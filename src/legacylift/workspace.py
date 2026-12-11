"""The generated Maven project on disk."""

from __future__ import annotations

from pathlib import Path

from .models import SourceFile

SKIP_DIRS = {"target", ".git", ".idea"}
TEXT_SUFFIXES = {".java", ".xml", ".yml", ".yaml", ".properties", ".md", ".sql"}


class UnsafePathError(ValueError):
    pass


class Project:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, rel: str) -> Path:
        """Paths come from model output: refuse anything that escapes the project."""
        target = (self.root / rel).resolve()
        if not target.is_relative_to(self.root) or target == self.root:
            raise UnsafePathError(f"refusing to write outside the project: {rel!r}")
        return target

    def write(self, files: list[SourceFile]) -> list[str]:
        written = []
        for f in files:
            target = self.resolve(f.path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f.content, encoding="utf-8")
            written.append(target.relative_to(self.root).as_posix())
        return written

    def files(self, under: str = "") -> list[SourceFile]:
        base = self.root / under
        if not base.exists():
            return []
        out = []
        for p in sorted(base.rglob("*")):
            rel = p.relative_to(self.root)
            if not p.is_file() or SKIP_DIRS.intersection(rel.parts):
                continue
            if p.suffix not in TEXT_SUFFIXES or "golden" in rel.parts:
                continue
            out.append(SourceFile(path=rel.as_posix(), content=p.read_text(encoding="utf-8")))
        return out

    def main_files(self) -> list[SourceFile]:
        return [f for f in self.files() if not f.path.startswith("src/test/")]

    def test_files(self) -> list[SourceFile]:
        return self.files("src/test")
