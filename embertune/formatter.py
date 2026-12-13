"""Track metadata clean-up and file naming."""
import re
import unicodedata

UNKNOWN_ALBUM = "Unknown Album"

FEATURING_IN_TITLE = re.compile(r"\s*[(\[]?(?:feat\.|ft\.|featuring|with)\s+(.*?)[)\]]?$", re.IGNORECASE)
ARTIST_SEPARATOR = re.compile(r"\s+(?:&|x|feat\.|ft\.|with)\s+|,\s+", re.IGNORECASE)
FORBIDDEN_FILENAME_CHARACTERS = re.compile(r'[\\/*?:"<>|]')
RESERVED_WINDOWS_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}
MAX_FILENAME_LENGTH = 150

# Plain words the user types into the naming pattern (no curly braces, so it
# stays approachable for non-programmers), one set per UI language. This is
# the single source of truth: the frontend receives it via Api.get_app_info.
PATTERN_WORDS = {
    "en": {"artist": "Artist", "title": "Title", "album": "Album", "featuring": "Ft"},
    "cs": {"artist": "Interpret", "title": "Název", "album": "Album", "featuring": "Ft"},
}
PATTERN_WORD_REGEX = {
    language: re.compile(r"\b(" + "|".join(re.escape(word) for word in words.values()) + r")\b")
    for language, words in PATTERN_WORDS.items()
}


def default_naming_pattern(language: str) -> str:
    words = PATTERN_WORDS.get(language, PATTERN_WORDS["en"])
    return f"{words['artist']} - {words['title']}"


def parse_metadata(title: str, artist_field: str) -> tuple[str, str, list[str]]:
    """Split Shazam's title/artist strings into (clean title, main artist, all artists).

    "Song (feat. B)" by "A & C" -> ("Song", "A", ["A", "C", "B"]); the main
    artist always comes first, the order is stable and duplicates are dropped.
    """
    featured = []
    match = FEATURING_IN_TITLE.search(title)
    if match:
        featured = re.split(r",|&", match.group(1))
        title = title[:match.start()].strip()

    artist_parts = ARTIST_SEPARATOR.split(artist_field)
    main_artist = artist_parts[0].strip()
    names = [name.strip() for name in [main_artist, *artist_parts, *featured]]
    all_artists = list(dict.fromkeys(name for name in names if name))
    return title, main_artist, all_artists


def build_filename(*, title: str, main_artist: str, all_artists: list[str], album: str,
                   pattern: str, language: str) -> str:
    language = language if language in PATTERN_WORDS else "en"
    role_of_word = {word: role for role, word in PATTERN_WORDS[language].items()}
    featuring = [name for name in all_artists if name != main_artist]
    values = {
        "artist": main_artist,
        "title": title,
        "album": album or UNKNOWN_ALBUM,
        "featuring": f"ft. {', '.join(featuring)}" if featuring else "",
    }

    pattern = pattern or default_naming_pattern(language)
    name = PATTERN_WORD_REGEX[language].sub(lambda match: values[role_of_word[match.group(1)]], pattern)

    # Tidy up what an empty value (e.g. no featuring artists) leaves behind.
    name = re.sub(r"\(\s*\)|\[\s*\]", "", name)
    name = re.sub(r"\s{2,}", " ", name).strip(" -")
    return sanitize_filename(name) + ".mp3"


def sanitize_filename(stem: str) -> str:
    """Make a file name stem safe on Windows (no extension expected)."""
    stem = "".join(char for char in stem if unicodedata.category(char) not in ("Cc", "Cf"))
    stem = FORBIDDEN_FILENAME_CHARACTERS.sub("", stem)
    stem = stem[:MAX_FILENAME_LENGTH].strip(" .")
    if stem.split(".")[0].upper() in RESERVED_WINDOWS_NAMES:
        stem = f"_{stem}"
    return stem or "Unknown"


def guess_title_artist(text: str) -> tuple[str, str]:
    """Best-effort (title, artist) from an "Artist - Title" string such as a
    YouTube video title or a file name; the suggestion shown when Shazam fails."""
    text = (text or "").strip()
    match = re.match(r"^(.*?)\s+-\s+(.*)$", text)
    if match:
        return match.group(2).strip(), match.group(1).strip()
    return text, ""
