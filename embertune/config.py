"""User settings, stored in %APPDATA%\\EmberTune\\config.json."""
import json
import os
from pathlib import Path

APP_NAME = "EmberTune"
LANGUAGES = ("en", "cs")
MAX_PATTERN_LENGTH = 200

DEFAULT_CONFIG = {
    "output_folder": None,  # None = default_output_folder()
    "naming_pattern": "",  # "" = the default pattern of the current language
    "language": "en",
}


def config_dir() -> Path:
    path = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_output_folder() -> Path:
    return Path.home() / "Music" / APP_NAME


def output_folder(config: dict) -> Path:
    return Path(config["output_folder"]) if config["output_folder"] else default_output_folder()


def load_config() -> dict:
    try:
        stored = json.loads((config_dir() / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stored = {}
    return _validated({**DEFAULT_CONFIG, **stored} if isinstance(stored, dict) else DEFAULT_CONFIG)


def save_config(config: dict) -> dict:
    config = _validated({**DEFAULT_CONFIG, **config})
    # Write a temp file and swap it in, so a crash never leaves a half-written config.
    path = config_dir() / "config.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)
    return config


def _validated(config: dict) -> dict:
    """Keep only known keys with sane values; anything else falls back to the default."""
    output = config.get("output_folder")
    pattern = config.get("naming_pattern")
    language = config.get("language")
    return {
        "output_folder": output if isinstance(output, str) and output else None,
        "naming_pattern": pattern[:MAX_PATTERN_LENGTH] if isinstance(pattern, str) else "",
        "language": language if language in LANGUAGES else DEFAULT_CONFIG["language"],
    }
