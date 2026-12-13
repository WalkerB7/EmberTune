"""Self-update via GitHub Releases.

The release workflow attaches an Inno Setup installer named
EmberTune-Setup-<version>.exe to every release. The app compares the latest
release with its own version, downloads that installer, verifies its SHA-256
and runs it silently; the installer replaces the app and starts it again.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
import urllib.request
from pathlib import Path

from .config import APP_NAME
from .version import GITHUB_REPO, __version__

API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases/"
INSTALLER_NAME = re.compile(rf"^{APP_NAME}-Setup-\d+\.\d+\.\d+\.exe$")
DOWNLOAD_DIR = Path(tempfile.gettempdir()) / f"{APP_NAME}-update"
CHUNK_SIZE = 256 * 1024


def parse_version(text: str) -> tuple[int, ...] | None:
    """'v1.2.3' -> (1, 2, 3); None if the text isn't a version."""
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (text or "").strip())
    return tuple(int(part) for part in match.groups()) if match else None


def check_for_update(timeout: float = 8) -> dict | None:
    """Return the newer release ({"version", "url", "sha256", "page"}), or
    None if the app is up to date. Raises on network/API errors."""
    with urllib.request.urlopen(_request(API_URL), timeout=timeout) as response:
        release = json.load(response)

    latest = parse_version(release.get("tag_name"))
    current = parse_version(__version__)
    if not latest or not current or latest <= current:
        return None

    asset = next((item for item in release.get("assets", []) if INSTALLER_NAME.match(item.get("name", ""))), None)
    if not asset:
        return None

    # Only ever run an installer that comes from our own releases and whose
    # checksum GitHub reports; anything else is ignored rather than trusted.
    url = asset.get("browser_download_url", "")
    digest = asset.get("digest") or ""
    if not url.startswith(f"{RELEASES_URL}download/") or not digest.startswith("sha256:"):
        return None

    page = release.get("html_url", "")
    return {
        "version": ".".join(str(number) for number in latest),
        "url": url,
        "sha256": digest.removeprefix("sha256:").lower(),
        "page": page if page.startswith(RELEASES_URL) else f"{RELEASES_URL}latest",
    }


def download_installer(release: dict, on_progress=None, timeout: float = 30) -> Path:
    """Download the release's installer into the temp folder, verify its
    SHA-256 and return its path."""
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = DOWNLOAD_DIR / f"{APP_NAME}-Setup-{release['version']}.exe"
    partial = target.with_suffix(".part")

    checksum = hashlib.sha256()
    with urllib.request.urlopen(_request(release["url"]), timeout=timeout) as response, open(partial, "wb") as file:
        total_bytes = int(response.headers.get("Content-Length") or 0)
        downloaded = 0
        while chunk := response.read(CHUNK_SIZE):
            file.write(chunk)
            checksum.update(chunk)
            downloaded += len(chunk)
            if on_progress and total_bytes:
                on_progress(min(100, downloaded * 100 // total_bytes))

    if checksum.hexdigest() != release["sha256"]:
        partial.unlink(missing_ok=True)
        raise RuntimeError("The downloaded installer failed the checksum verification.")

    partial.replace(target)
    return target


def launch_installer(installer: Path) -> None:
    """Start the installer detached; /autoupdate=1 makes it relaunch the app
    when done (see [Run] in packaging/installer.iss)."""
    os.startfile(str(installer), "open", "/SILENT /SP- /NOCANCEL /SUPPRESSMSGBOXES /NORESTART /autoupdate=1")


def remove_old_downloads() -> None:
    shutil.rmtree(DOWNLOAD_DIR, ignore_errors=True)


def _request(url: str) -> urllib.request.Request:
    return urllib.request.Request(
        url, headers={"User-Agent": f"{APP_NAME}/{__version__}", "Accept": "application/vnd.github+json"}
    )
