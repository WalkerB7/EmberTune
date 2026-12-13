"""Reading and writing ID3 tags of MP3 files."""
from pathlib import Path

from mutagen import MutagenError
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3NoHeaderError
from mutagen.mp3 import MP3


def is_mp3(file_path: Path) -> bool:
    try:
        MP3(file_path)
    except MutagenError:
        return False
    return True


def read_tags(file_path: Path) -> dict:
    try:
        tags = EasyID3(file_path)
    except MutagenError:
        return {"title": "", "artists": []}
    return {"title": tags.get("title", [""])[0], "artists": tags.get("artist", [])}


def write_tags(file_path: Path, *, title: str, main_artist: str, all_artists: list[str], album: str) -> None:
    try:
        tags = EasyID3(file_path)
    except ID3NoHeaderError:
        tags = EasyID3()

    tags["title"] = title
    tags["album"] = album
    tags["performer"] = main_artist
    tags["artist"] = all_artists
    tags.save(file_path)
