"""Guards for what HACS and Home Assistant read from the repo."""

import json
import re
import struct
from pathlib import Path

import pytest

INTEGRATION = Path("custom_components/swile")


def flatten(data: dict, prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(flatten(value, path))
        else:
            flat[path] = value
    return flat


def load(lang: str) -> dict[str, str]:
    return flatten(
        json.loads((INTEGRATION / "translations" / f"{lang}.json").read_text())
    )


def test_french_has_exactly_the_english_keys() -> None:
    assert load("fr").keys() == load("en").keys()


def test_translations_keep_their_placeholders() -> None:
    en, fr = load("en"), load("fr")
    for key, text in en.items():
        assert set(re.findall(r"{(\w+)}", text)) == set(
            re.findall(r"{(\w+)}", fr[key])
        ), key


@pytest.mark.parametrize(("name", "size"), [("icon.png", 256), ("icon@2x.png", 512)])
def test_brand_icons_have_the_required_size(name: str, size: int) -> None:
    header = (INTEGRATION / "brand" / name).read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", header[16:24]) == (size, size)
