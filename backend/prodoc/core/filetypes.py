from pathlib import PurePath

# Ingestion formats (plan §2, Module 1) → coarse "kind" used for engine routing.
KINDS: dict[str, str] = {
    **dict.fromkeys(["pdf"], "pdf"),
    **dict.fromkeys(["png", "jpg", "jpeg", "tif", "tiff", "webp", "bmp", "gif"], "image"),
    **dict.fromkeys(["epub", "cbz", "fb2", "mobi", "xps"], "ebook"),
    **dict.fromkeys(["txt", "md"], "text"),
    **dict.fromkeys(["docx", "doc", "rtf", "odt", "xlsx", "xls", "csv", "pptx", "ppt"], "office"),
    **dict.fromkeys(["mp3", "wav", "m4a", "flac", "ogg"], "audio"),
    **dict.fromkeys(["mp4", "mov", "mkv", "webm"], "video"),
    **dict.fromkeys(["zip", "cbr"], "archive"),
}


def extension(filename: str) -> str:
    return PurePath(filename).suffix.lower().lstrip(".")


def kind_for(filename: str) -> str | None:
    return KINDS.get(extension(filename))
