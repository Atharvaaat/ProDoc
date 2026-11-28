from prodoc.ocr.base import OCRProvider
from prodoc.ocr.providers.cloud import (
    AWSTextractProvider, AzureDocumentIntelligenceProvider, GoogleVisionProvider, MistralOCRProvider,
)
from prodoc.ocr.providers.local import (
    DocTRProvider, EasyOCRProvider, PaddleOCRProvider, RapidOCRProvider, TesseractProvider,
)
from prodoc.ocr.providers.vlm import AnthropicProvider, OpenAICompatibleProvider

# Order of LOCAL_PREFERENCE = what "auto" picks for textless pages when no default integration exists.
LOCAL_PREFERENCE = ["paddleocr", "doctr", "rapidocr", "easyocr", "tesseract"]

PROVIDERS: dict[str, OCRProvider] = {p.type: p for p in (
    TesseractProvider(), RapidOCRProvider(), PaddleOCRProvider(), EasyOCRProvider(), DocTRProvider(),
    GoogleVisionProvider(), AzureDocumentIntelligenceProvider(), AWSTextractProvider(), MistralOCRProvider(),
    AnthropicProvider(), OpenAICompatibleProvider(),
)}

BUILTIN = [
    {"type": "auto", "name": "Automatic", "category": "builtin", "granularity": "word", "installed": True,
     "install_hint": None, "requires_integration": False, "settings_schema": {}, "presets": [],
     "description": "Use the embedded text layer; OCR textless pages with the workspace's default OCR "
                    "integration, else the best installed local engine."},
    {"type": "native", "name": "Embedded text layer", "category": "builtin", "granularity": "word",
     "installed": True, "install_hint": None, "requires_integration": False, "settings_schema": {},
     "presets": [], "description": "Exact text from digital PDFs/EPUBs via PyMuPDF. Never OCRs."},
]


def catalog() -> list[dict]:
    return BUILTIN + [p.describe() for p in PROVIDERS.values()]


def get_provider(provider_type: str) -> OCRProvider:
    try:
        return PROVIDERS[provider_type]
    except KeyError:
        raise KeyError(f"Unknown OCR provider type '{provider_type}'. Known: {', '.join(PROVIDERS)}") from None


def first_installed_local() -> OCRProvider | None:
    return next((PROVIDERS[t] for t in LOCAL_PREFERENCE if PROVIDERS[t].installed()), None)
