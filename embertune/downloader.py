"""YouTube link resolution and audio download via yt-dlp."""
import importlib.resources
from pathlib import Path

import yt_dlp
import yt_dlp_ejs
from yt_dlp.utils import DownloadError

from . import tools

YOUTUBE_EXTRACTORS = ["youtube", "youtube:tab", "youtube:playlist"]

# Fragments of yt-dlp errors that mean YouTube changed something on its side
# and only a newer yt-dlp (= a newer EmberTune) will fix it.
YOUTUBE_CHANGED_MARKERS = (
    "Sign in to confirm", "HTTP Error 403", "Requested format is not available",
    "n challenge", "nsig", "Signature solving failed", "JavaScript runtime", "Unable to extract",
)


class YouTubeChanged(Exception):
    """YouTube refused the download in a way a yt-dlp update usually fixes."""


def resolve_url(url: str) -> list[dict]:
    """List the videos behind a link (one for a video, many for a playlist)
    without downloading anything."""
    with yt_dlp.YoutubeDL(_options(extract_flat="in_playlist", skip_download=True)) as youtube:
        info = _run(lambda: youtube.extract_info(url, download=False))

    if "entries" not in info:
        if info.get("live_status") in ("is_live", "is_upcoming"):
            raise ValueError("Live streams can't be downloaded.")
        return [_entry(info, url)]

    entries = {}
    for item in info.get("entries") or []:
        # Channel links contain nested tabs/playlists; only plain videos qualify.
        if not item or item.get("ie_key", "Youtube") != "Youtube" or not item.get("id"):
            continue
        if item.get("live_status") in ("is_live", "is_upcoming"):
            continue
        entries.setdefault(item["id"], _entry(item, f"https://www.youtube.com/watch?v={item['id']}"))
    return list(entries.values())


def download_audio(video_url: str, output_dir: Path) -> Path:
    """Download one video as MP3 into output_dir and return the file's path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    options = _options(
        format="bestaudio/best",
        outtmpl=str(output_dir / "%(id)s.%(ext)s"),
        noplaylist=True,
        match_filter=yt_dlp.utils.match_filter_func("!is_live"),
        ffmpeg_location=str(tools.require(tools.FFMPEG)),
        postprocessors=[{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}],
    )
    with yt_dlp.YoutubeDL(options) as youtube:
        info = _run(lambda: youtube.extract_info(video_url, download=True))

    downloads = info.get("requested_downloads") or []
    if not downloads:
        raise ValueError("Nothing was downloaded (live stream or unavailable video).")
    return Path(downloads[0]["filepath"])


def check_setup() -> str:
    """Self-test: can yt-dlp use the bundled Deno and the EJS challenge solver?"""
    solver = importlib.resources.files("yt_dlp_ejs.yt.solver")
    if not solver.joinpath("core.min.js").is_file():
        raise RuntimeError("yt-dlp-ejs solver scripts are missing")
    with yt_dlp.YoutubeDL(_options()) as youtube:
        deno = youtube._js_runtimes.get("deno")
        if not deno or not deno.info:
            raise RuntimeError("yt-dlp can't use the bundled Deno")
    return f"yt-dlp {yt_dlp.version.__version__}, ejs {yt_dlp_ejs.version}, deno {deno.info.version}"


def _options(**extra) -> dict:
    return {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "allowed_extractors": YOUTUBE_EXTRACTORS,
        "js_runtimes": {"deno": {"path": str(tools.require(tools.DENO))}},
        **extra,
    }


def _run(extract):
    try:
        return extract()
    except DownloadError as error:
        message = str(error)
        if any(marker in message for marker in YOUTUBE_CHANGED_MARKERS):
            raise YouTubeChanged(message) from error
        raise


def _entry(info: dict, url: str) -> dict:
    thumbnails = info.get("thumbnails") or []
    # yt-dlp lists thumbnails smallest first; the second one is a good list size.
    thumbnail = thumbnails[min(len(thumbnails) - 1, 1)].get("url") if thumbnails else info.get("thumbnail")
    return {
        "id": info["id"],
        "title": info.get("title") or info["id"],
        "url": url,
        "duration": _format_duration(info.get("duration")),
        "thumbnail": thumbnail,
    }


def _format_duration(seconds: float | None) -> str | None:
    if not seconds:
        return None
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
