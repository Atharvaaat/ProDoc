"""Translation engine ("translate"): translate a document's blocks and rebuild it in the target
language with the original layout (plan §2, Module 5).

Provider (the job's `provider`):
  "auto"    → the workspace's default enabled anthropic/openai_compatible integration (else the first one),
              else local NLLB when installed
  "int_..." → an integration whose provider_type is "anthropic" or "openai_compatible"
  "nllb"    → local facebook/nllb-200-distilled-600M via transformers (optional extra `translate-local`)

Outputs: translation/translated-text.json, an enriched document model (translations under
block.metadata["translations"][lang]; original text untouched), translation/translated-<lang>.md, and
translation/translated-<lang>.pdf (PDF input) or translation/translated-<lang>.png (image input).
"""

import asyncio
import re
from typing import Any

from sqlalchemy import select

from prodoc.engines.base import EngineError, EngineInfo, EngineResult, JobContext, ProcessingEngine
from prodoc.engines.extraction.engine import to_markdown
from prodoc.engines.translation.languages import LANGUAGES, language_name
from prodoc.engines.translation.render import RenderItem, render_image, render_pdf
from prodoc.engines.translation.translators import (
    LLM_TYPES, AnthropicTranslator, NLLBTranslator, OpenAICompatibleTranslator, Translator, nllb_available,
    translate_items,
)
from prodoc.integrations.credentials import IntegrationError, resolve_integration
from prodoc.models import Integration
from prodoc.schemas.document_model import Block, DocumentModel


def _ts(seconds: float, sep: str) -> str:
    ms = max(0, int(round(float(seconds) * 1000)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def subtitles(cues: list[tuple[float, float, str | None, str]]) -> tuple[str, str]:
    """(SRT, WebVTT) from (start_s, end_s, speaker, text) cues."""
    srt, vtt = [], ["WEBVTT\n"]
    for i, (start, end, speaker, text) in enumerate(cues, 1):
        text = text.strip()
        srt.append(f"{i}\n{_ts(start, ',')} --> {_ts(end, ',')}\n{f'[{speaker}] ' if speaker else ''}{text}\n")
        vtt.append(f"{i}\n{_ts(start, '.')} --> {_ts(end, '.')}\n{f'<v {speaker}>' if speaker else ''}{text}\n")
    return "\n".join(srt), "\n".join(vtt)

TEXT_TYPES = {"paragraph", "heading", "line", "table"}
_SEP = re.compile(r"^\|?\s*:?-{2,}")


def _lang_tag(code: str) -> str:
    return re.sub(r"[^A-Za-z0-9-]", "", code.replace("_", "-")) or "xx"


def table_markdown(rows: list[list[str | None]]) -> str:
    cell = lambda c: (c or "").replace("\n", " ").replace("|", "/").strip()  # noqa: E731
    head, *body = rows
    lines = ["| " + " | ".join(cell(c) for c in head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(cell(c) for c in r) + " |" for r in body]
    return "\n".join(lines)


def parse_table(md: str) -> list[list[str]]:
    rows = []
    for ln in md.strip().splitlines():
        s = ln.strip()
        if not s.startswith("|") or _SEP.match(s):
            continue
        rows.append([c.strip() for c in s.strip("|").split("|")])
    return rows


def _source_text(b: Block) -> str:
    if b.type == "table" and b.rows:
        return table_markdown(b.rows)
    return b.text


def _keep_lines(text: str) -> bool:
    lines = [ln for ln in text.split("\n") if ln.strip()]
    return len(lines) > 1 and sum(len(ln) for ln in lines) / len(lines) < 28


def _font_size(b: Block) -> float | None:
    fs = b.metadata.get("font_size")
    if fs:
        return float(fs)
    if b.words:
        hs = sorted(w.bbox[3] - w.bbox[1] for w in b.words)
        return hs[len(hs) // 2] * 0.8
    return None


class TranslationEngine(ProcessingEngine):
    info = EngineInfo(
        engine_id="translate",
        name="Translation",
        version="0.1.0",
        description="Translate a document into another language while preserving layout: translated PDF / image, "
                    "per-block translations and an enriched document model. LLM (Claude, OpenAI-compatible) or local NLLB.",
        input_types=["pdf", "image", "ebook", "text", "audio", "video"],
        output_types=["translation", "document_model", "translated_document", "translated_markdown",
                      "subtitles_srt", "subtitles_vtt"],
        capabilities=["document_translation", "layout_preserving_translation", "glossary", "partial_translation"],
        default_provider="auto",
        requires=["ocr"],
        config_schema={
            "type": "object",
            "required": ["target_language"],
            "properties": {
                "target_language": {"type": "string", "description": "ISO 639-1 code, e.g. fr, hi, de, zh",
                                    "examples": sorted(LANGUAGES)},
                "source_language": {"type": "string", "description": "Optional; auto-detected by LLM providers."},
                "block_ids": {"type": "array", "items": {"type": "string"},
                              "description": "Translate only these blocks (default: all text blocks)."},
                "glossary": {"type": "object", "additionalProperties": {"type": "string"},
                             "description": "Fixed term → translation pairs (LLM providers)."},
                "preserve_layout": {"type": "boolean", "default": True,
                                    "description": "Also produce a translated PDF/PNG with the original layout."},
            },
        },
    )

    def get_capabilities(self) -> EngineInfo:
        info = self.info.model_copy()
        info.providers = [
            {"name": "auto", "description": "Default anthropic/openai_compatible integration, else local NLLB.",
             "available": True},
            {"name": "anthropic", "description": "Claude via an Anthropic integration (pass the integration id).",
             "available": False, "requires_integration": True},
            {"name": "openai_compatible", "description": "Any OpenAI-compatible chat endpoint via an integration "
                                                          "(pass the integration id).",
             "available": False, "requires_integration": True},
            {"name": "nllb", "description": "Local NLLB-200 (facebook/nllb-200-distilled-600M), offline. "
                                            "pip install -e '.[translate-local]'.",
             "available": nllb_available(), "requires_integration": False},
        ]
        return info

    def resolve_provider(self, requested: str | None) -> str:
        spec = requested or "auto"
        if spec == "auto" or spec.startswith("int_"):
            return spec
        if spec == "nllb":
            if not nllb_available():
                raise EngineError("Provider 'nllb' is not installed on this deployment "
                                  "(pip install -e '.[translate-local]').")
            return spec
        raise EngineError(f"Unknown translation provider '{spec}'. Use auto, nllb, or the id of an "
                          "anthropic / openai_compatible integration.")

    def _translator(self, ctx: JobContext) -> Translator:
        spec = ctx.provider or "auto"
        if spec == "nllb":
            return NLLBTranslator()
        ws = ctx.document.workspace_id
        if spec == "auto":
            integ = ctx.session.scalars(
                select(Integration).where(Integration.workspace_id == ws, Integration.enabled.is_(True),
                                          Integration.provider_type.in_(LLM_TYPES))
                .order_by(Integration.is_default.desc(), Integration.created_at)).first()
            if integ is None:
                if nllb_available():
                    return NLLBTranslator()
                raise EngineError("No translation provider: add an anthropic or openai_compatible integration "
                                  "(or install the local NLLB extra) and pass it as the provider.")
            spec = integ.id
        try:
            r = resolve_integration(ctx.session, ws, spec, allowed_types=LLM_TYPES)
        except IntegrationError as e:
            raise EngineError(str(e)) from None
        cls = AnthropicTranslator if r.provider_type == "anthropic" else OpenAICompatibleTranslator
        return cls(r.settings, r.id, r.name)

    async def process(self, ctx: JobContext) -> EngineResult:
        cfg = ctx.config
        target = str(cfg.get("target_language") or "").strip()
        if not target:
            raise EngineError("config.target_language is required (e.g. 'fr', 'hi', 'de').")
        source = (str(cfg.get("source_language") or "").strip() or None)
        glossary = cfg.get("glossary") or None
        if glossary is not None and (not isinstance(glossary, dict)
                                     or not all(isinstance(k, str) and isinstance(v, str) for k, v in glossary.items())):
            raise EngineError("config.glossary must be an object of term → translation strings.")
        only = set(cfg.get("block_ids") or [])
        model, dm_art = await ctx.load_document_model()
        warnings: list[str] = []

        # Collect blocks; short sequential ids keep prompts small and map results back 1:1.
        targets: list[tuple[str, int, Block]] = []
        for p in model.pages:
            for b in p.blocks:
                if b.type not in TEXT_TYPES or not _source_text(b).strip():
                    continue
                if only and b.block_id not in only:
                    continue
                targets.append((str(len(targets)), p.page_number, b))
        if only:
            unknown = only - {b.block_id for _, _, b in targets}
            if unknown:
                warnings.append(f"Unknown or non-text block ids ignored: {', '.join(sorted(unknown))}.")
        if not targets:
            raise EngineError("Nothing to translate: the document model has no text blocks"
                              + (" matching block_ids." if only else " — run 'ocr' first."))

        translator = self._translator(ctx)
        if glossary and translator.provider_type == "nllb":
            warnings.append("The NLLB provider does not support glossaries; glossary ignored.")
        items = [{"id": k, "text": _source_text(b)} for k, _, b in targets]
        try:
            run = await translate_items(translator, items, target, source, glossary)
        finally:
            await translator.aclose()
        if run.missing:
            warnings.append(f"{len(run.missing)} block(s) were not returned by the model and remain untranslated.")
        if not run.texts:
            raise EngineError("The provider returned no translations.")

        provider_info = {"provider": translator.label, "provider_type": translator.provider_type,
                         "integration_id": translator.integration_id, "model": run.model}
        lang = target
        entries: list[dict[str, Any]] = []
        render_items: list[RenderItem] = []
        skipped_geometry = 0
        for k, page_number, b in targets:
            text = run.texts.get(k)
            if text is None:
                continue
            b.metadata.setdefault("translations", {})[lang] = text
            rows = None
            if b.type == "table" and b.rows:
                parsed = parse_table(text)
                if len(parsed) == len(b.rows) and all(len(r) == len(o) for r, o in zip(parsed, b.rows)):
                    rows = parsed
                    b.metadata.setdefault("translated_rows", {})[lang] = rows
            entry = {"block_id": b.block_id, "page": page_number, "type": b.type, "bbox": list(b.bbox),
                     "source": _source_text(b), "translation": text}
            if rows is not None:
                entry["rows"] = rows
            entries.append(entry)
            if b.metadata.get("bbox_precision") == "page":
                skipped_geometry += 1  # no real geometry (page-level OCR) → can't place it on the page
            elif not (b.type == "table" and b.metadata.get("source") == "text_layer"):
                # Text-layer tables are drawn by their underlying text blocks; OCR tables are their own region.
                render_items.append(RenderItem(page_number, tuple(b.bbox), text, b.type, rows,
                                               _font_size(b), _keep_lines(b.text) or b.type == "table"))
        model.metadata.setdefault("translations", {})[lang] = {
            **provider_info, "source_language": source or run.detected_source_language,
            "blocks": len(entries), "job_id": ctx.job_id,
        }

        new_dm = await ctx.save_document_model(model, depends_on=[dm_art.id])
        ids = [new_dm.id]
        source_chars = sum(len(e["source"]) for e in entries)
        report = {
            "document_id": ctx.document.id, "target_language": lang,
            "source_language": source or run.detected_source_language, **provider_info,
            "usage": run.usage, "blocks": entries,
        }
        tag = _lang_tag(lang)
        ids.append((await ctx.save("translation/translated-text.json", report, "translation",
                                   depends_on=[new_dm.id], metadata={"target_language": lang})).id)

        md_model = DocumentModel.model_validate(model.model_dump())
        for p in md_model.pages:
            for b in p.blocks:
                tr = b.metadata.get("translations", {}).get(lang)
                if tr is not None:
                    b.text = tr
                    if b.type == "table":
                        b.rows = b.metadata.get("translated_rows", {}).get(lang)
                        if not b.rows:  # shape changed: emit the model's markdown table as-is
                            b.type = "paragraph"
        md_model.metadata["title"] = f"{model.metadata.get('title') or model.file.name} ({language_name(lang)})"
        ids.append((await ctx.save(f"translation/translated-{tag}.md", to_markdown(md_model), "translated_markdown",
                                   depends_on=[new_dm.id], content_type="text/markdown",
                                   metadata={"target_language": lang})).id)

        outputs: list[str] = []
        kind = ctx.document.kind
        if cfg.get("preserve_layout", True) and render_items:
            if skipped_geometry:
                warnings.append(f"{skipped_geometry} block(s) have only page-level positions (OCR provider gave no "
                                "boxes) and were not placed in the translated layout.")
            original = await ctx.read_original()
            if kind == "pdf":
                widths = {p.page_number: p.width for p in model.pages}
                pdf, _ = await asyncio.to_thread(render_pdf, original, render_items, widths)
                art = await ctx.save(f"translation/translated-{tag}.pdf", pdf, "translated_document",
                                     depends_on=[new_dm.id], content_type="application/pdf",
                                     metadata={"target_language": lang, "format": "pdf"})
                ids.append(art.id)
                outputs.append(art.path)
            elif kind == "image":
                pages = await asyncio.to_thread(render_image, original, render_items)
                for n, png in pages:
                    name = f"translated-{tag}.png" if len(pages) == 1 else f"translated-{tag}-p{n}.png"
                    art = await ctx.save(f"translation/{name}", png, "translated_document", depends_on=[new_dm.id],
                                         content_type="image/png",
                                         metadata={"target_language": lang, "format": "png", "page": n})
                    ids.append(art.id)
                    outputs.append(art.path)

        # Time-based models (audio/video transcripts): translated subtitles from block start/end times.
        cues = []
        for p in model.pages:
            if p.unit != "s":
                continue
            for b in p.blocks:
                tr = b.metadata.get("translations", {}).get(lang)
                if tr is None:
                    continue
                start = b.metadata.get("start", b.bbox[0])
                end = b.metadata.get("end", b.bbox[2])
                cues.append((float(start), float(end), b.metadata.get("speaker"), tr))
        if cues:
            cues.sort(key=lambda c: c[0])
            srt, vtt = subtitles(cues)
            meta = {"target_language": lang, "cues": len(cues)}
            for ext, body, atype, ctype in (("srt", srt, "subtitles_srt", "application/x-subrip"),
                                            ("vtt", vtt, "subtitles_vtt", "text/vtt")):
                art = await ctx.save(f"translation/translated-{tag}.{ext}", body, atype, depends_on=[new_dm.id],
                                     content_type=ctype, metadata=meta)
                ids.append(art.id)
                outputs.append(art.path)

        return EngineResult(summary={
            "target_language": lang,
            "source_language": source or run.detected_source_language,
            "blocks_translated": len(entries),
            "blocks_requested": len(targets),
            "characters": source_chars,
            **provider_info,
            "requests": run.requests,
            "usage": run.usage,
            "outputs": outputs,
            "warnings": warnings,
        }, artifact_ids=ids)
