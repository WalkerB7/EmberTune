"""Bundled helper programs: ffmpeg (audio conversion) and Deno (lets yt-dlp
solve YouTube's JavaScript challenges).

The installed app carries them in <bundle>/tools; when running from source,
`packaging/build.ps1 -ToolsOnly` fetches the same pinned versions into
build/tools. They are always run by absolute path, never looked up on PATH.
"""
import subprocess
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    TOOLS_DIR = Path(sys._MEIPASS) / "tools"
else:
    TOOLS_DIR = Path(__file__).resolve().parent.parent / "build" / "tools"

FFMPEG = TOOLS_DIR / "ffmpeg.exe"
DENO = TOOLS_DIR / "deno.exe"

# Keeps console windows from flashing up when the windowed app runs a tool.
NO_WINDOW = subprocess.CREATE_NO_WINDOW


def require(tool: Path) -> Path:
    if not tool.exists():
        raise FileNotFoundError(
            f"{tool.name} is missing in {tool.parent}. "
            "From source, run: .\\packaging\\build.ps1 -ToolsOnly"
        )
    return tool


def run(tool: Path, *arguments: str, timeout: float = 120) -> bytes:
    """Run a bundled tool without a console window and return its stdout."""
    command = [str(require(tool)), *arguments]
    return subprocess.run(command, capture_output=True, check=True, timeout=timeout, creationflags=NO_WINDOW).stdout


def version(tool: Path) -> str:
    argument = "--version" if tool == DENO else "-version"
    return run(tool, argument).decode(errors="replace").splitlines()[0]
