"""Local OCR engines. Each is optional: install the package and it lights up in the catalog.
Models are loaded once per settings combination and reused across pages and jobs."""

import asyncio
import csv
import io
import subprocess
from functools import lru_cache
from typing import Any

from prodoc.ocr.base import (
    OCRBlock, OCRProvider, OCRResult, OCRUnavailable, OCRWord, PageImage, SettingField,
    poly_to_box, split_line_into_words, union,
)

# 3-letter (Tesseract) ↔ 2-letter codes for the common languages
_ISO3_TO_2 = {"eng": "en", "hin": "hi", "fra": "fr", "deu": "de", "spa": "es", "ita": "it", "por": "pt",
              "jpn": "ja", "kor": "ko", "chi_sim": "ch", "ara": "ar", "rus": "ru", "mar": "mr", "tam": "ta"}


def _lang2(lang: str | None, default: str = "en") -> str:
    if not lang:
        return default
    return _ISO3_TO_2.get(lang, lang)


class TesseractProvider(OCRProvider):
    type = "tesseract"
    name = "Tesseract"
    category = "local"
    description = "Classic open-source OCR, 100+ languages, word boxes and confidences."
    granularity = "word"
    binaries = ("tesseract",)
    install_hint = "apt install tesseract-ocr tesseract-ocr-<lang>  (or brew install tesseract)"
    requires_integration = False
    max_concurrency = 2
    settings_schema = {
        "language": SettingField(label="Language(s)", default="eng", description="e.g. eng, eng+hin"),
        "psm": SettingField(type="integer", label="Page segmentation mode", default=3),
        "binary": SettingField(label="Binary path", default="tesseract"),
    }

    async def recognize(self, page: PageImage, s: dict[str, Any]) -> OCRResult:
        lang = page.language or s["language"]
        cmd = [s["binary"], "stdin", "stdout", "-l", lang, "--psm", str(s["psm"]), "tsv"]
        proc = await asyncio.to_thread(subprocess.run, cmd, input=page.png, capture_output=True, timeout=300)
        if proc.returncode != 0:
            raise OCRUnavailable(f"tesseract failed: {proc.stderr.decode(errors='replace')[:300]}")
        lines: dict[tuple, list[OCRWord]] = {}
        for row in csv.DictReader(io.StringIO(proc.stdout.decode(errors="replace")), delimiter="\t",
                                  quoting=csv.QUOTE_NONE):
            text = (row.get("text") or "").strip()
            if row.get("level") != "5" or not text:
                continue
            x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
            conf = float(row["conf"]) / 100 if float(row["conf"]) >= 0 else None
            key = (row["block_num"], row["par_num"], row["line_num"])
            lines.setdefault(key, []).append(OCRWord(text, (x, y, x + w, y + h), conf))
        blocks = [OCRBlock(" ".join(w.text for w in ws), union(w.bbox for w in ws), _mean(ws), "line", ws)
                  for ws in lines.values()]
        return OCRResult(blocks, "word", model=f"tesseract:{lang}")


def _mean(words: list[OCRWord]) -> float | None:
    c = [w.confidence for w in words if w.confidence is not None]
    return round(sum(c) / len(c), 4) if c else None


@lru_cache(maxsize=4)
def _rapidocr():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


class RapidOCRProvider(OCRProvider):
    type = "rapidocr"
    name = "RapidOCR (PaddleOCR models on ONNX)"
    category = "local"
    description = "Lightweight CPU OCR using PaddleOCR's models via ONNX Runtime. Line-level boxes."
    granularity = "line"
    python_packages = ("rapidocr_onnxruntime",)
    install_hint = "pip install rapidocr_onnxruntime"
    requires_integration = False
    max_concurrency = 1
    settings_schema = {
        "min_confidence": SettingField(type="number", label="Minimum confidence", default=0.5),
    }

    async def recognize(self, page: PageImage, s: dict[str, Any]) -> OCRResult:
        def run():
            result, _ = _rapidocr()(page.as_array())
            return result or []

        blocks = []
        for poly, text, conf in await asyncio.to_thread(run):
            if float(conf) < s["min_confidence"] or not text.strip():
                continue
            box = poly_to_box(poly)
            blocks.append(OCRBlock(text, box, float(conf), "line", split_line_into_words(text, box, float(conf))))
        return OCRResult(blocks, "line", model="rapidocr-onnx")


@lru_cache(maxsize=4)
def _paddle(lang: str, use_angle_cls: bool):
    from paddleocr import PaddleOCR

    try:  # PaddleOCR 3.x
        return PaddleOCR(lang=lang, use_textline_orientation=use_angle_cls)
    except TypeError:  # 2.x
        return PaddleOCR(lang=lang, use_angle_cls=use_angle_cls, show_log=False)


class PaddleOCRProvider(OCRProvider):
    type = "paddleocr"
    name = "PaddleOCR"
    category = "local"
    description = "High-accuracy multilingual OCR (PP-OCR). GPU optional. Line-level boxes."
    granularity = "line"
    python_packages = ("paddleocr",)
    install_hint = "pip install paddlepaddle paddleocr   (paddlepaddle-gpu for CUDA)"
    requires_integration = False
    max_concurrency = 1
    settings_schema = {
        "language": SettingField(label="Language", default="en", description="PaddleOCR code: en, ch, hi, fr, ..."),
        "use_angle_cls": SettingField(type="boolean", label="Detect rotated text", default=True),
    }

    async def recognize(self, page: PageImage, s: dict[str, Any]) -> OCRResult:
        lang = _lang2(page.language, s["language"]) if page.language else s["language"]

        def run():
            ocr = _paddle(lang, bool(s["use_angle_cls"]))
            img = page.as_array()
            if hasattr(ocr, "predict"):  # 3.x
                out = []
                for res in ocr.predict(img):
                    r = res.json.get("res", res.json) if hasattr(res, "json") else res
                    out += list(zip(r["rec_polys"], r["rec_texts"], r["rec_scores"]))
                return out
            res = ocr.ocr(img, cls=bool(s["use_angle_cls"])) or [[]]
            return [(box, txt, conf) for box, (txt, conf) in (res[0] or [])]

        blocks = []
        for poly, text, conf in await asyncio.to_thread(run):
            if not str(text).strip():
                continue
            box = poly_to_box(poly)
            blocks.append(OCRBlock(str(text), box, float(conf), "line", split_line_into_words(str(text), box, float(conf))))
        return OCRResult(blocks, "line", model=f"paddleocr:{lang}")


@lru_cache(maxsize=4)
def _easyocr(langs: tuple[str, ...], gpu: bool):
    import easyocr

    return easyocr.Reader(list(langs), gpu=gpu)


class EasyOCRProvider(OCRProvider):
    type = "easyocr"
    name = "EasyOCR"
    category = "local"
    description = "PyTorch OCR supporting 80+ languages including Indic scripts. Line-level boxes."
    granularity = "line"
    python_packages = ("easyocr",)
    install_hint = "pip install easyocr"
    requires_integration = False
    max_concurrency = 1
    settings_schema = {
        "languages": SettingField(label="Languages", default="en", description="Comma-separated, e.g. en,hi"),
        "gpu": SettingField(type="boolean", label="Use GPU", default=False),
    }

    async def recognize(self, page: PageImage, s: dict[str, Any]) -> OCRResult:
        langs = tuple(x.strip() for x in s["languages"].split(",") if x.strip())
        res = await asyncio.to_thread(lambda: _easyocr(langs, bool(s["gpu"])).readtext(page.as_array()))
        blocks = []
        for poly, text, conf in res:
            box = poly_to_box(poly)
            blocks.append(OCRBlock(text, box, float(conf), "line", split_line_into_words(text, box, float(conf))))
        return OCRResult(blocks, "line", model=f"easyocr:{','.join(langs)}")


@lru_cache(maxsize=4)
def _doctr(det: str, reco: str, device: str):
    from doctr.models import ocr_predictor

    model = ocr_predictor(det_arch=det, reco_arch=reco, pretrained=True)
    return model.to(device) if device != "cpu" else model


class DocTRProvider(OCRProvider):
    type = "doctr"
    name = "docTR"
    category = "local"
    description = "Deep-learning OCR (detection + recognition) with word-level boxes. Used by the legacy translator."
    granularity = "word"
    python_packages = ("doctr",)
    install_hint = "pip install 'python-doctr[torch]'"
    requires_integration = False
    max_concurrency = 1
    settings_schema = {
        "det_arch": SettingField(label="Detection model", default="db_resnet50"),
        "reco_arch": SettingField(label="Recognition model", default="crnn_vgg16_bn"),
        "device": SettingField(label="Device", default="cpu", enum=["cpu", "cuda"]),
    }

    async def recognize(self, page: PageImage, s: dict[str, Any]) -> OCRResult:
        doc = await asyncio.to_thread(lambda: _doctr(s["det_arch"], s["reco_arch"], s["device"])([page.as_array()]))
        W, H = page.width, page.height
        blocks = []
        for b in doc.pages[0].blocks:
            for line in b.lines:
                words = [OCRWord(w.value, (w.geometry[0][0] * W, w.geometry[0][1] * H,
                                           w.geometry[1][0] * W, w.geometry[1][1] * H), float(w.confidence))
                         for w in line.words]
                if words:
                    blocks.append(OCRBlock(" ".join(w.text for w in words), union(w.bbox for w in words),
                                           _mean(words), "line", words))
        return OCRResult(blocks, "word", model=f"doctr:{s['det_arch']}+{s['reco_arch']}")
