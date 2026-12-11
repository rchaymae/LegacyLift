"""Where generated code is compiled and run: a Docker container or the local machine.

Generated code is untrusted (a model wrote it), so Docker is the default. Local mode
exists for machines that already have GnuCOBOL, a JDK and Maven installed.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Literal, Protocol

IMAGE = "legacylift-sandbox:latest"
M2_VOLUME = "legacylift-m2"


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def log(self, limit: int = 12000) -> str:
        text = (self.stdout + "\n" + self.stderr).strip()
        return text if len(text) <= limit else "...(truncated)...\n" + text[-limit:]


class Sandbox(Protocol):
    name: str

    def run(
        self, cmd: list[str], cwd: Path, stdin: str | None = None, timeout: int = 900
    ) -> Result: ...

    def has(self, tool: str) -> bool: ...


def _exec(argv: list[str], cwd: Path | None, stdin: str | None, timeout: int) -> Result:
    try:
        p = subprocess.run(
            argv, cwd=cwd, input=stdin, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return Result(124, "", f"timed out after {timeout}s: {' '.join(argv)}")
    except FileNotFoundError as e:
        return Result(127, "", str(e))
    return Result(p.returncode, p.stdout, p.stderr)


class LocalSandbox:
    name = "local"

    def run(self, cmd, cwd, stdin=None, timeout=900):
        return _exec(cmd, cwd, stdin, timeout)

    def has(self, tool: str) -> bool:
        return shutil.which(tool) is not None


class DockerSandbox:
    """Runs each command in a fresh container with only the run folder mounted."""

    name = "docker"

    def __init__(self, mount_root: Path, image: str = IMAGE) -> None:
        self.mount_root = mount_root.resolve()
        self.image = image

    def run(self, cmd, cwd, stdin=None, timeout=900):
        rel = Path(cwd).resolve().relative_to(self.mount_root)
        argv = [
            "docker", "run", "--rm", "-i",
            "-v", f"{self.mount_root}:/work",
            "-v", f"{M2_VOLUME}:/root/.m2",
            "-w", f"/work/{rel.as_posix()}",
            self.image, *cmd,
        ]  # fmt: skip
        return _exec(argv, None, stdin, timeout)

    def has(self, tool: str) -> bool:
        return True  # the image ships GnuCOBOL, JDK 21 and Maven


def docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    return _exec(["docker", "image", "inspect", IMAGE], None, None, 30).ok


def build_image() -> Result:
    dockerfile = resources.files("legacylift") / "resources" / "Dockerfile"
    with resources.as_file(dockerfile) as path:
        return _exec(
            ["docker", "build", "-t", IMAGE, "-f", str(path), str(path.parent)], None, None, 1800
        )


def make_sandbox(kind: Literal["auto", "docker", "local"], mount_root: Path) -> Sandbox:
    if kind == "docker" or (kind == "auto" and docker_ready()):
        return DockerSandbox(mount_root)
    return LocalSandbox()
