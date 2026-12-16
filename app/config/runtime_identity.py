from hashlib import sha256
import json
from pathlib import Path
import platform
import subprocess


def source_manifest(root: Path) -> list[tuple[str, str]]:
    files = sorted((root / "app").rglob("*.py"))
    return [
        (path.relative_to(root).as_posix(), sha256(path.read_bytes()).hexdigest())
        for path in files
    ]


def source_digest(root: Path) -> str:
    manifest = source_manifest(root)
    return sha256(json.dumps(manifest, separators=(",", ":")).encode()).hexdigest()


def _git_head(root: Path) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True,
            stderr=subprocess.DEVNULL, timeout=2,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None


SOURCE_ROOT = Path(__file__).resolve().parents[2]
# Capture once when the backend imports the analysis pipeline.
_IDENTITY = {
    "version": 2,
    "backend_source_sha256": source_digest(SOURCE_ROOT),
    "git_head": _git_head(SOURCE_ROOT),
    "python_version": platform.python_version(),
}


def analysis_runtime_identity() -> dict:
    return _IDENTITY.copy()
