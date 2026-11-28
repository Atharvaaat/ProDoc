# ProDoc backend

FastAPI service implementing the foundation from [`../plan.md`](../plan.md): document management,
the ProDoc Document Model, a pluggable engine registry, a DB-backed job/workflow runner, and the
artifact manager over swappable object storage.

## Run

The backend runs in the `Prodoc_env` conda environment:

```sh
conda env create -f environment.yml          # first time (or: conda env update -f environment.yml)
conda activate Prodoc_env
uvicorn prodoc.main:app --reload              # http://localhost:8000/docs
python -m pytest
```

Extras: `pip install -e ".[postgres,s3]"` for Postgres / MinIO; OCR engines below.

Defaults: SQLite at `./data/prodoc.db`, objects under `./data/objects`, an embedded worker inside
the API. For separate workers set `PRODOC_RUN_WORKER_IN_API=false` and run `python -m prodoc.worker`.
See `.env.example` for Postgres / MinIO settings.

## Try it

```sh
curl -F file=@invoice.pdf -F template=secure_document localhost:8000/api/v1/documents
curl localhost:8000/api/v1/executions/<execution_id>
curl localhost:8000/api/v1/documents/<document_id>/model
```

## OCR providers & integrations

The `ocr` engine always reads the embedded text layer first, then OCRs pages without one
(`ocr_mode: "fallback"`) or every page (`"force"`) with the job's `provider`:

| Category | Providers | Setup |
| --- | --- | --- |
| Local | `tesseract`, `rapidocr`, `paddleocr`, `easyocr`, `doctr` | install the package (`pip install -e ".[ocr-paddle]"` etc.) or binary; usable by name |
| Cloud OCR | `google_vision`, `azure_document_intelligence`, `aws_textract`, `mistral_ocr` | create an integration with credentials |
| Vision-language models | `anthropic` (Claude, via the official SDK), `openai_compatible` (vLLM / SGLang / Ollama / LM Studio / gateways; presets for olmOCR, Qwen2.5-VL, Nanonets-OCR, dots.ocr, Gemini) | create an integration |

`provider` = `auto` (default integration → best installed local engine), `native`, a local engine name, or an
integration id. Integrations live at `/api/v1/integrations`; secrets are Fernet-encrypted at rest
(`PRODOC_SECRET_KEY`, or an auto-generated dev key file) and never returned — responses list only `secrets_set`.
`POST /api/v1/integrations/{id}/test` OCRs a generated test image.

Every OCR block records `metadata.bbox_precision` (`word` / `line` / `block` / `page`). PII found in blocks without
exact word boxes is anchored to the whole block, so redaction over-covers rather than leaks.

The Claude provider uses `claude-opus-5-5` with schema-constrained JSON output and the server-side refusal
fallback (`fallbacks: "default"`, toggle `refusal_fallback`); prompts treat page text as data, not instructions.

## Layout

| Path | What |
| --- | --- |
| `prodoc/schemas/document_model.py` | ProDoc Document Model — pages, blocks, words, bboxes, entities, processing history |
| `prodoc/engines/base.py` | Engine contract, providers, `JobContext` (the only way engines touch data) |
| `prodoc/engines/{extraction,classification,pii}` | `ocr`, `classify`, `pii`, `redact` engines |
| `prodoc/orchestration/jobs.py` | Job runner: DAG deps, retries, per-document serialization, crash recovery |
| `prodoc/orchestration/workflows.py` | Workflow definitions (Studio backend) + templates |
| `prodoc/ocr/` | OCR provider contract, local / cloud / VLM providers, resolution + page rendering |
| `prodoc/api/integrations.py` | Provider catalog and integrations (Models & Providers) |
| `prodoc/artifacts/manager.py` | Versioned artifacts with dependency tracking |
| `prodoc/storage/` | `ObjectStorageConnector` + local and S3/MinIO adapters |
| `prodoc/api/` | REST API (`/api/v1/...`) |

## Adding an engine

Subclass `ProcessingEngine`, declare `info: EngineInfo` (and `providers` if several implementations),
implement `async process(ctx)`, read with `ctx.load_document_model()` / `ctx.read_original()`, write
with `ctx.save(...)` / `ctx.save_document_model(...)`, and register it in `engines/registry.py`.
It then shows up in `/api/v1/engines`, `/api/v1/process/{id}` and workflows automatically.

## Data infrastructure (Connections, Collections, API keys)

| Area | Endpoints |
| --- | --- |
| Collections | `/api/v1/collections` CRUD, `POST/GET /collections/{id}/documents`, `DELETE /collections/{id}/documents/{doc}`; `GET /documents?collection_id=`, upload form field `collection_id` |
| Connections | `/api/v1/connections` CRUD, `GET /connections/providers`, `POST /{id}/test`, `GET /{id}/health`, `GET /{id}/browse?prefix=`, `POST /{id}/import`, `GET /{id}/sync-jobs` |
| URL import | `POST /api/v1/documents/import-url {url, template?, collection_id?}` |
| Storage Manager | `GET /api/v1/artifacts/search`, `GET /api/v1/storage/usage` |
| API keys | `GET/POST /api/v1/api-keys`, `DELETE /api/v1/api-keys/{id}` (revoke) |
| Modules | `GET /api/v1/modules`, `GET /api/v1/modules/{ocr,pii,translation,vision,media,conversion}` |

Connectors live in `prodoc/connectors/` (`DataConnector`: `list_objects`, `read`, `health_check`): S3-compatible
(`s3`, `minio`, `r2`, `b2`; needs `.[s3]`), `local` (root must be inside `PRODOC_LOCAL_CONNECTION_ROOTS`, keys
confined to the root), `http` (SSRF guard: public addresses only, redirects re-checked, size cap, HTML refused) and
an `sftp` stub. Imports reuse the upload rules (type, size, checksum dedup, templates) and record `data_sync_jobs`.
Connection secrets are Fernet-encrypted like integrations and never returned (`secrets_set` only).

API keys: `Authorization: Bearer pdk_...` authenticates to the key's workspace (a different `X-Workspace-Id` → 403);
only a SHA-256 hash is stored and the secret is shown once.

| Setting | Default | Meaning |
| --- | --- | --- |
| `PRODOC_LOCAL_CONNECTION_ROOTS` | empty (disabled) | comma-separated directories local connections may use |
| `PRODOC_ALLOW_PRIVATE_URLS` | `false` | allow URL import from private/loopback addresses |
| `PRODOC_REQUIRE_API_KEY` | `false` | reject `/api/*` requests without a valid API key (`/health` stays open) |

## Vision & media engines

**`vision`** (pdf, image) — `config.task`: `detect` (`labels` list, empty = everything notable), `faces` (faces + ID
documents), `charts` (charts/diagrams + summaries), `describe`, `extract_images`; plus `pages`, `dpi` (150),
`min_confidence`, `annotate`. `provider`: an `anthropic` / `openai_compatible` integration id (VLM, boxes normalized
0–1000), `yolo` (`.[vision-yolo]`, detect only, closed vocabulary filtered by `labels`), `builtin` (extract_images
only) or `auto` (default VLM integration, else yolo). Outputs: `visual/detections.json` + `.csv`, `visual/annotated.pdf`
(PDF; rect annotations + labels) or `visual/annotated.png` (image), `visual/descriptions.json`,
`visual/images/page-NNN-img-K.png` + `visual/images.json`. Boxes are in Document Model page units (pt / px); an
existing document model gets `page.metadata["vision"]`.

**`media`** (audio, video; needs ffmpeg/ffprobe) — always probes streams into `document.metadata["media"]`.
`task: "transcribe"` (default; `language`, `model`, `diarize`, `chunk_seconds` ≤ 600, `page_seconds` 60) with
`provider` = `faster_whisper` (`.[media-whisper]`) or an `openai_compatible` integration id (`POST
{base_url}/audio/transcriptions`, verbose_json — OpenAI, Groq, speaches/faster-whisper-server); audio is normalized to
16 kHz mono WAV and sent in ≤10-minute chunks with offset timestamps. Outputs `media/transcript.{json,srt,vtt,txt}`
and a time-based document model: one page per `page_seconds` window, one block per segment with
bbox `(start_s, 0, end_s, 1)` and `page.metadata.time_unit = "s"`. `task: "frames"` (video): `frame_mode`
`scene` (`scene_threshold` 0.3, first frame always kept) or `interval` (`frame_interval_s`) →
`media/frames/frame-NNNN.png` + `media/frames.json`. Video `/preview?page=N` returns the frame at (N−1)·10 s.

## Translation & conversion engines

`translate` (requires `ocr`, or `media` for audio/video; pdf/image/ebook/text/audio/video). Config: `target_language` (required, ISO code e.g. `fr`, `hi`),
`source_language` (optional, auto-detected), `block_ids`, `glossary` ({term: translation}), `preserve_layout` (true).
`provider`: `auto` (default anthropic/openai_compatible integration, else local NLLB), an `int_…` integration id
of type `anthropic` / `openai_compatible`, or `nllb` (`pip install -e ".[translate-local]"`). Blocks go to the LLM in
batches (≤40 blocks / ≤6k chars) with ids, schema-constrained JSON; text is treated as data, not instructions.
Outputs: `translation/translated-text.json`, an enriched document model (`block.metadata.translations[lang]`,
`translated_rows[lang]` for tables), `translation/translated-<lang>.md`, and `translation/translated-<lang>.pdf`
(source text redacted, translation laid into the same box with `insert_htmlbox`) or `…/translated-<lang>.png`.
Transcripts (time-based models, unit `s`) also get `translation/translated-<lang>.srt` / `.vtt`.

`convert` config `format`: `docx` | `markdown` | `html` | `json` | `epub` | `txt` | `searchable_pdf` (all from the
document model) or `pdf` (office → PDF via LibreOffice headless; image/e-book/text → PDF via PyMuPDF; no OCR needed).
Options `include_tables`, `include_page_breaks`, `include_images` (DOCX), `language` (HTML/EPUB). Output:
`conversion/<stem>.<ext>` (`conversion/<stem>-searchable.pdf` for searchable PDFs), artifact type `conversion`.
DOCX needs `pip install -e ".[convert]"`; office → PDF needs `soffice` on PATH (or `PRODOC_SOFFICE`).
