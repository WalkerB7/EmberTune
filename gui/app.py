"""EmberTune window: a pywebview backend whose public Api methods are called
from gui/web/src/app.js. Long work (download + recognition, saving) runs as a
background Job that the frontend polls."""
import asyncio
import copy
import ctypes
import os
import re
import sys
import threading
import time
import webbrowser
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
if not FROZEN:
    # Running from source: make the embertune package importable.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import webview

from embertune import config, downloader, formatter, recognizer, tagger, tools, updater
from embertune.version import __version__

WEB_DIR = Path(sys._MEIPASS) / "web" if FROZEN else Path(__file__).resolve().parent / "web"
FINISHED_STATUSES = {"ready", "not_recognized", "saved", "error"}
WEBVIEW2_DOWNLOAD_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"


class Job:
    """One background task and the per-entry status the frontend shows."""

    def __init__(self, kind: str, entries: list[dict]):
        self.kind = kind
        self.entries = entries
        self.finished = False
        self.error_code = None
        self.cancelled = threading.Event()
        self._lock = threading.Lock()

    def entry(self, index: int) -> dict:
        with self._lock:
            return dict(self.entries[index])

    def update(self, index: int, status: str, **fields) -> None:
        with self._lock:
            self.entries[index].update(status=status, **fields)

    def finish(self, detail: str, error_code: str | None = None) -> None:
        """Mark the job done; entries it never got to are failed with `detail`."""
        with self._lock:
            for entry in self.entries:
                if entry["status"] not in FINISHED_STATUSES:
                    entry.update(status="error", detail=detail)
            self.error_code = error_code
            self.finished = True

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "kind": self.kind,
                "finished": self.finished,
                "error_code": self.error_code,
                "entries": copy.deepcopy(self.entries),
            }


class Api:
    def __init__(self):
        self._lock = threading.Lock()
        self._config = config.load_config()
        self._job = None
        self._last_processing = None
        self._release = None
        self._update = {"state": "idle", "progress": 0, "error": None}

    # ----- App info & settings ---------------------------------------------

    def get_app_info(self):
        return {
            "version": __version__,
            "can_update": FROZEN,
            "pattern_words": formatter.PATTERN_WORDS,
            "settings": self.get_settings(),
        }

    def get_settings(self):
        with self._lock:
            return {**self._config, "output_folder": str(config.output_folder(self._config))}

    def save_settings(self, naming_pattern, language):
        with self._lock:
            self._config = config.save_config(
                {**self._config, "naming_pattern": naming_pattern, "language": language}
            )
        return self.get_settings()

    def pick_output_folder(self):
        folder = _open_dialog(webview.FileDialog.FOLDER)
        if folder:
            with self._lock:
                self._config = config.save_config({**self._config, "output_folder": folder[0]})
        return self.get_settings()

    # ----- Jobs ----------------------------------------------------------------

    def resolve_url(self, url):
        try:
            return {"entries": downloader.resolve_url(str(url))}
        except Exception as error:
            return {"error": str(error)}

    def start_download(self, entries):
        pending = [
            {"id": str(entry["id"]), "title": str(entry["title"]), "url": str(entry["url"]), "status": "pending"}
            for entry in entries
        ]
        return self._start_job("processing", pending, self._process, True)

    def start_reformat(self, source):
        """Let the user pick a folder or MP3 files (source = "folder" | "files")
        and recognize them; paths never come from the frontend."""
        if source == "folder":
            folder = _open_dialog(webview.FileDialog.FOLDER)
            paths = sorted(Path(folder[0]).glob("*.mp3")) if folder else []
        else:
            files = _open_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=("MP3 (*.mp3)",))
            paths = [Path(path) for path in files or []]
        if not paths:
            return {"started": False}

        pending = [
            {"id": str(path), "title": path.stem, "file_path": str(path), "status": "pending"}
            for path in paths
        ]
        return self._start_job("processing", pending, self._process, False)

    def start_saving(self, edits):
        """Save the reviewed entries; only their id and edited title/artist come
        from the frontend, everything else from the finished processing job."""
        with self._lock:
            processed = self._last_processing
        known = {entry["id"]: entry for entry in processed.snapshot()["entries"]} if processed else {}

        pending = []
        for edit in edits:
            entry = known.get(str(edit.get("id")))
            if entry and entry["status"] in ("ready", "not_recognized"):
                title = str(edit.get("title") or "").strip()
                artist = str(edit.get("artist") or "").strip()
                pending.append({**entry, "title": title, "artist": artist, "status": "pending", "detail": None})
        return self._start_job("saving", pending, self._save)

    def get_job(self):
        with self._lock:
            job = self._job
        return job.snapshot() if job else None

    def cancel_job(self):
        with self._lock:
            if self._job:
                self._job.cancelled.set()

    def _start_job(self, kind, entries, worker, *args):
        with self._lock:
            if self._job and not self._job.finished and not self._job.cancelled.is_set():
                return {"error_code": "busy"}
            job = self._job = Job(kind, entries)
            if kind == "processing":
                self._last_processing = job
        threading.Thread(target=self._run_job, args=(job, worker, *args), daemon=True).start()
        return {"started": True, **job.snapshot()}

    def _run_job(self, job, worker, *args):
        # Whatever happens, the job ends up finished - the frontend must never
        # wait on a dead thread.
        detail, error_code = "Cancelled", None
        try:
            worker(job, *args)
        except downloader.YouTubeChanged as error:
            detail, error_code = str(error), "youtube_changed"
        except BaseException as error:
            detail = str(error) or type(error).__name__
        finally:
            job.finish(detail, error_code)

    def _process(self, job, from_youtube):
        asyncio.run(self._process_entries(job, from_youtube))

    async def _process_entries(self, job, from_youtube):
        """Download (YouTube) or take (local MP3) each entry and recognize it.
        YouTubeChanged and ShazamUnavailable stop the whole job: every
        remaining track would fail the same way."""
        async with recognizer.open_session() as shazam:
            for index in range(len(job.entries)):
                if job.cancelled.is_set():
                    return
                entry = job.entry(index)
                try:
                    if from_youtube:
                        job.update(index, "downloading")
                        file_path = downloader.download_audio(entry["url"], config.output_folder(self._config))
                    else:
                        file_path = Path(entry["file_path"])
                        if not tagger.is_mp3(file_path):
                            raise ValueError("Not an MP3 file.")
                    job.update(index, "recognizing", file_path=str(file_path), file=file_path.name)
                    recognized = await recognizer.recognize(shazam, file_path)
                    job.update(index, **_describe(recognized, entry, file_path, from_youtube))
                except (downloader.YouTubeChanged, recognizer.ShazamUnavailable):
                    raise
                except Exception as error:
                    job.update(index, "error", detail=str(error))

    def _save(self, job):
        with self._lock:
            pattern, language = self._config["naming_pattern"], self._config["language"]

        for index in range(len(job.entries)):
            if job.cancelled.is_set():
                return
            entry = job.entry(index)
            file_path = Path(entry["file_path"])
            job.update(index, "saving")
            try:
                all_artists = _artists_after_edit(entry)
                filename = formatter.build_filename(
                    title=entry["title"], main_artist=entry["artist"], all_artists=all_artists,
                    album=entry["album"], pattern=pattern, language=language,
                )
                tagger.write_tags(
                    file_path, title=entry["title"], main_artist=entry["artist"],
                    all_artists=all_artists, album=entry["album"],
                )
                target = _free_path(file_path, filename)
                if target.name != file_path.name:
                    file_path.rename(target)
                job.update(index, "saved", file=target.name)
            except Exception as error:
                job.update(index, "error", file=file_path.name, detail=str(error))

    # ----- Self-update -----------------------------------------------------------

    def check_for_update(self):
        try:
            release = updater.check_for_update()
        except Exception as error:
            return {"available": False, "error": str(error)}
        with self._lock:
            self._release = release
        return {"available": True, "version": release["version"]} if release else {"available": False}

    def open_release_page(self):
        with self._lock:
            release = self._release
        if release:
            webbrowser.open(release["page"])

    def start_update(self):
        if not FROZEN:
            return {"error_code": "dev_mode"}
        with self._lock:
            release = self._release
            if not release:
                return {"error_code": "no_update"}
            if self._update["state"] not in ("downloading", "installing"):
                self._update = {"state": "downloading", "progress": 0, "error": None}
                threading.Thread(target=self._install_update, args=(release,), daemon=True).start()
        return {"started": True}

    def get_update_state(self):
        with self._lock:
            return dict(self._update)

    def _install_update(self, release):
        def on_progress(percent):
            with self._lock:
                self._update["progress"] = percent

        try:
            installer = updater.download_installer(release, on_progress)
            with self._lock:
                self._update = {"state": "installing", "progress": 100, "error": None}
            updater.launch_installer(installer)
        except Exception as error:
            with self._lock:
                self._update = {"state": "error", "progress": 0, "error": str(error)}
            return

        # Let the UI show "installing", then exit so the installer can replace
        # our files; it starts the app again when it's done.
        time.sleep(1.5)
        self.quit_app()

    def quit_app(self):
        if webview.windows:
            webview.windows[0].destroy()


def _open_dialog(dialog_type, **options):
    if not webview.windows:
        return None
    return webview.windows[0].create_file_dialog(dialog_type, **options)


def _describe(recognized, entry, file_path, from_youtube):
    """Entry fields after recognition; when Shazam doesn't know the track,
    a guess from the video title / existing tags / file name is offered."""
    if recognized:
        title, main_artist, all_artists = formatter.parse_metadata(recognized["title"], recognized["artist"])
        return {
            "status": "ready", "title": title, "artist": main_artist, "recognized_artist": main_artist,
            "all_artists": all_artists, "album": recognized["album"], "confidence": recognized["confidence"],
        }

    if from_youtube:
        title, artist = formatter.guess_title_artist(entry["title"])
    else:
        tags = tagger.read_tags(file_path)
        if tags["title"]:
            title, artist = tags["title"], (tags["artists"] or [""])[0]
        else:
            title, artist = formatter.guess_title_artist(file_path.stem)
    return {
        "status": "not_recognized", "title": title, "artist": artist, "recognized_artist": artist,
        "all_artists": [artist] if artist else [], "album": formatter.UNKNOWN_ALBUM,
    }


def _artists_after_edit(entry):
    """All artists with the (possibly edited) main artist first; the originally
    recognized main artist is dropped so a corrected name doesn't linger as "ft."."""
    featured = [name for name in entry["all_artists"] if name != entry["recognized_artist"]]
    return [name for name in dict.fromkeys([entry["artist"], *featured]) if name]


def _free_path(current, filename):
    """Rename target that never overwrites a different existing file."""
    target = current.with_name(filename)
    counter = 2
    while target.exists() and not _same_file(target, current):
        target = current.with_name(f"{Path(filename).stem} ({counter}).mp3")
        counter += 1
    return target


def _same_file(first, second):
    try:
        return os.path.samefile(first, second)
    except OSError:
        return False


def _protect_js_bridge():
    """pywebview lets JavaScript call any attribute path of the Api object,
    including _private methods and dunder chains. Only plain public names may
    pass, so a foreign page that ends up in the window can't reach the rest."""
    from webview.platforms import edgechromium

    original = edgechromium.js_bridge_call

    def guarded(window, name, *args):
        if isinstance(name, str) and re.fullmatch(r"[A-Za-z]\w*", name):
            return original(window, name, *args)

    edgechromium.js_bridge_call = guarded


def _self_test(report_path):
    """Smoke test of a built app, run by packaging/build.ps1: are the bundled
    tools present and usable? Exit code 0 = everything works."""
    checks = {
        "ffmpeg": lambda: tools.version(tools.FFMPEG),
        "deno": lambda: tools.version(tools.DENO),
        "youtube": downloader.check_setup,
        "recognition": lambda: asyncio.run(recognizer.check_setup()),
    }
    lines, failed = [], False
    for name, check in checks.items():
        try:
            lines.append(f"OK    {name}: {check()}")
        except Exception as error:
            failed = True
            lines.append(f"FAIL  {name}: {error!r}")
    Path(report_path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if failed else 0


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        sys.exit(_self_test(sys.argv[2]))

    updater.remove_old_downloads()
    webview.create_window(
        "EmberTune",
        str(WEB_DIR / "index.html"),
        js_api=Api(),
        width=900,
        height=720,
        resizable=False,
        background_color="#100a0c",
    )
    try:
        _protect_js_bridge()
        webview.start(gui="edgechromium")
    except Exception as error:
        message = (
            "EmberTune needs the Microsoft Edge WebView2 Runtime.\n"
            f"Download it from {WEBVIEW2_DOWNLOAD_URL}\n\n({error})"
        )
        ctypes.windll.user32.MessageBoxW(None, message, "EmberTune", 0x10)


if __name__ == "__main__":
    main()
