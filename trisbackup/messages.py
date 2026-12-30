# Load paired locale resources and preserve the canonical values used by saved profiles.
import json
import re
from functools import lru_cache
from pathlib import Path

LOCALES = Path(__file__).resolve().parents[1] / "assets" / "locales"


# Require a unique key for every message.
def unique(pairs):
    result = {}
    for key, text in pairs:
        if key in result or not isinstance(text, str) or not text.strip():
            raise ValueError(f"Invalid localization entry {key}")
        result[key] = text
    return result


# Read only files in the packaged catalog directory.
@lru_cache(maxsize=None)
def catalog(code):
    if not re.fullmatch("[a-z]{2}(?:-[A-Z]{2})?", code):
        raise ValueError(code)
    return json.loads(
        (LOCALES / (code + ".json")).read_text(encoding="utf-8-sig"), object_pairs_hook=unique
    )


SOURCE = catalog("es")


# Check translated placeholders before substituting user-controlled values.
def validate(code):
    items = catalog(code)
    if set(items) != set(SOURCE):
        raise ValueError(f"{code}: mismatched keys {set(items) ^ set(SOURCE)}")
    for key, text in items.items():
        fields = re.findall(r"\{[0-9]+\}", SOURCE[key])
        if sorted(fields) != sorted(re.findall(r"\{[0-9]+\}", text)):
            raise ValueError(f"{code}: mismatched fields in {key}")
        if fields and re.search("[{}]", re.sub(r"\{\d+\}", "", text)):
            raise ValueError(f"{code}: unsafe placeholder in {key}")
    return items["_language"]


# A new complete locale file is discovered without a change to the settings screen.
LANGUAGES = {}
for path in sorted(LOCALES.glob("*.json"), key=lambda p: p.stem != "es"):
    name = validate(path.stem)
    if name in LANGUAGES:
        raise ValueError(f"Duplicate language {name}")
    LANGUAGES[name] = path.stem


# Carry formatted arguments alongside the canonical string until it reaches a display surface.
class TemplateText(str):
    pass


# Construct text by ID while retaining stable Spanish routing and persistence tokens.
def message_text(key, *args, before="", after=""):
    text = SOURCE[key]
    if not args:
        return before + text + after
    result = TemplateText(before + text.format(*args) + after)
    result.template = (key, args, before, after)
    return result
