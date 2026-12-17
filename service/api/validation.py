import re

LANGUAGES = set(
    "bg hr cs da nl en et fi fr de el hu it lv lt mt pl pt ro sk sl es sv ru uk".split()
)
FORMATS = {"wav", "flac", "mp3", "mp4", "ogg", "webm", "m4a"}
NAME = re.compile(r"[A-Za-z0-9._-]{1,200}")


def only(data, *allowed):
    if not isinstance(data, dict):
        raise ValueError("Expected an object")
    extra = data.keys() - set(allowed)
    if extra:
        raise ValueError(f"Unsupported fields: {', '.join(sorted(extra))}")


def name_of(data):
    name = data.get("TranscriptionJobName")
    if not isinstance(name, str) or not NAME.fullmatch(name) or name in (".", ".."):
        raise ValueError("Invalid TranscriptionJobName")
    return name


def language(code):
    if not isinstance(code, str) or not re.fullmatch(r"[a-z]{2}(-[A-Z]{2})?", code):
        raise ValueError("Supply a language code such as en-US")
    if code.split("-")[0] not in LANGUAGES:
        raise ValueError("Unsupported language")
    return code
