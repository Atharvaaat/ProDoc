"""OCR provider contract. Every OCR backend — a local engine, a cloud OCR API or a vision-language
model — takes one rendered page image and returns blocks in *image pixel* coordinates. The
extraction engine maps them back into Document Model page units, so providers stay simple."""

import base64
import io
import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from importlib.util import find_spec
from typing import Any, Literal

from pydantic import BaseModel, Field

Granularity = Literal["word", "line", "block", "page"]
Category = Literal["builtin", "local", "cloud", "vlm"]
PxBox = tuple[float, float, float, float]


class OCRUnavailable(Exception):
    """Provider can't run here (missing package/binary/credentials). Permanent, user-facing."""


class OCRProviderError(Exception):
    """Provider rejected the request in a way retrying won't fix (bad key, bad model, refusal)."""


class SettingField(BaseModel):
    type: Literal["string", "number", "integer", "boolean"] = "string"
    label: str
    description: str | None = None
    default: Any = None
    required: bool = False
    secret: bool = False
    enum: list[str] | None = None


class Preset(BaseModel):
    id: str
    name: str
    description: str = ""
    settings: dict[str, Any] = Field(default_factory=dict)


@dataclass
class PageImage:
    png: bytes
    width: int
    height: int
    page_number: int
    language: str | None = None  # e.g. "eng", "en", "hi" — providers map as they need

    @property
    def b64(self) -> str:
        return base64.b64encode(self.png).decode()

    def as_array(self):
        import numpy as np
        from PIL import Image

        return np.array(Image.open(io.BytesIO(self.png)).convert("RGB"))


@dataclass
class OCRWord:
    text: str
    bbox: PxBox
    confidence: float | None = None


@dataclass
class OCRBlock:
    text: str
    bbox: PxBox | None  # None → whole page
    confidence: float | None = None
    type: str = "paragraph"  # paragraph | heading | table | line
    words: list[OCRWord] = field(default_factory=list)
    rows: list[list[str | None]] | None = None


@dataclass
class OCRResult:
    blocks: list[OCRBlock]
    granularity: Granularity
    model: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)


def union(boxes) -> PxBox:
    boxes = list(boxes)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def poly_to_box(points) -> PxBox:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def split_line_into_words(text: str, box: PxBox, confidence: float | None) -> list[OCRWord]:
    """Approximate word boxes for line-level engines by character share (marked 'line' precision)."""
    words = text.split()
    if not words:
        return []
    total = len(text)
    x0, y0, x1, y1 = box
    out, pos = [], 0
    for w in words:
        start = text.index(w, pos)
        end = start + len(w)
        out.append(OCRWord(w, (x0 + (x1 - x0) * start / total, y0, x0 + (x1 - x0) * end / total, y1), confidence))
        pos = end
    return out


class OCRProvider(ABC):
    type: str
    name: str
    category: Category
    description: str = ""
    granularity: Granularity = "word"
    python_packages: tuple[str, ...] = ()
    binaries: tuple[str, ...] = ()
    install_hint: str | None = None
    settings_schema: dict[str, SettingField] = {}
    presets: list[Preset] = []
    # Local engines can run with defaults and no integration; cloud/VLM need credentials/endpoints.
    requires_integration: bool = True
    max_concurrency: int = 4  # pages in flight for this provider

    def installed(self) -> bool:
        return all(find_spec(p) is not None for p in self.python_packages) and all(
            shutil.which(b) for b in self.binaries)

    def describe(self) -> dict[str, Any]:
        return {
            "type": self.type, "name": self.name, "category": self.category, "description": self.description,
            "granularity": self.granularity, "installed": self.installed(),
            "install_hint": None if self.installed() else self.install_hint,
            "requires_integration": self.requires_integration,
            "settings_schema": {k: v.model_dump(exclude_none=True) for k, v in self.settings_schema.items()},
            "presets": [p.model_dump() for p in self.presets],
        }

    def resolve_settings(self, settings: dict[str, Any], secrets: dict[str, str]) -> dict[str, Any]:
        """Apply defaults, check required fields. Secrets are merged in only here, at call time."""
        out = {}
        for key, f in self.settings_schema.items():
            src = secrets if f.secret else settings
            val = src.get(key, f.default)
            if f.required and val in (None, ""):
                raise OCRUnavailable(f"{self.name}: '{f.label}' is required — set it on the integration.")
            out[key] = val
        return out

    @abstractmethod
    async def recognize(self, page: PageImage, settings: dict[str, Any]) -> OCRResult: ...
