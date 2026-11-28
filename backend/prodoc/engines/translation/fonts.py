"""Pick an installed font file that can render a given script (for Pillow drawing and PDF text)."""

import os
from functools import lru_cache

FONT_DIRS = ["/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
             os.path.expanduser("~/.local/share/fonts"), "/Library/Fonts", "C:/Windows/Fonts"]

# (first codepoint, last codepoint, candidate font file names in order of preference)
SCRIPTS: list[tuple[int, int, list[str]]] = [
    (0x0900, 0x097F, ["NotoSansDevanagari-Regular.ttf", "Lohit-Devanagari.ttf", "Nakula.ttf"]),
    (0x0980, 0x09FF, ["NotoSansBengali-Regular.ttf", "Lohit-Bengali.ttf"]),
    (0x0A00, 0x0A7F, ["NotoSansGurmukhi-Regular.ttf", "Lohit-Gurmukhi.ttf"]),
    (0x0A80, 0x0AFF, ["NotoSansGujarati-Regular.ttf", "Lohit-Gujarati.ttf", "NotoSerifGujarati-Regular.ttf"]),
    (0x0B00, 0x0B7F, ["NotoSansOriya-Regular.ttf", "Lohit-Odia.ttf"]),
    (0x0B80, 0x0BFF, ["NotoSansTamil-Regular.ttf", "Lohit-Tamil.ttf"]),
    (0x0C00, 0x0C7F, ["NotoSansTelugu-Regular.ttf", "Lohit-Telugu.ttf", "NotoSerifTelugu-Regular.ttf"]),
    (0x0C80, 0x0CFF, ["NotoSansKannada-Regular.ttf", "Lohit-Kannada.ttf"]),
    (0x0D00, 0x0D7F, ["NotoSansMalayalam-Regular.ttf", "Lohit-Malayalam.ttf", "NotoSerifMalayalam-Regular.ttf"]),
    (0x0E00, 0x0E7F, ["NotoSansThai-Regular.ttf", "Loma.ttf", "Garuda.ttf"]),
    (0x0590, 0x05FF, ["NotoSansHebrew-Regular.ttf", "DejaVuSans.ttf"]),
    (0x0600, 0x06FF, ["NotoSansArabic-Regular.ttf", "NotoNaskhArabic-Regular.ttf", "DejaVuSans.ttf"]),
    (0x3040, 0x30FF, ["NotoSansCJK-Regular.ttc", "NotoSansCJKjp-Regular.otf", "DroidSansFallbackFull.ttf", "NotoSansCJK-Bold.ttc"]),
    (0x3400, 0x9FFF, ["NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf", "DroidSansFallbackFull.ttf", "NotoSansCJK-Bold.ttc"]),
    (0xAC00, 0xD7AF, ["NotoSansCJK-Regular.ttc", "NotoSansCJKkr-Regular.otf", "DroidSansFallbackFull.ttf", "NotoSansCJK-Bold.ttc"]),
]
DEFAULT = ["DejaVuSans.ttf", "NotoSans-Regular.ttf", "LiberationSans-Regular.ttf", "FreeSans.ttf", "Arial.ttf"]
DEFAULT_BOLD = ["DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "LiberationSans-Bold.ttf", "FreeSansBold.ttf"]


@lru_cache(maxsize=1)
def _index() -> dict[str, str]:
    found: dict[str, str] = {}
    for root in FONT_DIRS:
        if not os.path.isdir(root):
            continue
        for dirpath, _, files in os.walk(root):
            for f in files:
                found.setdefault(f, os.path.join(dirpath, f))
    return found


def _first(names: list[str]) -> str | None:
    idx = _index()
    return next((idx[n] for n in names if n in idx), None)


def font_for_text(text: str, bold: bool = False) -> str | None:
    """Font file path for the dominant non-Latin script in `text`, else a general sans font."""
    counts: dict[int, int] = {}
    for ch in text:
        cp = ord(ch)
        for i, (lo, hi, _) in enumerate(SCRIPTS):
            if lo <= cp <= hi:
                counts[i] = counts.get(i, 0) + 1
                break
    if counts:
        best = max(counts, key=counts.get)
        path = _first(SCRIPTS[best][2])
        if path:
            return path
    return _first(DEFAULT_BOLD if bold else DEFAULT) or (_first(DEFAULT) if bold else None)
