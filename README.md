<div align="center">

# ProDoc

**Every format. Every insight. One platform.**

ProDoc is an open-source content-intelligence platform that extracts, understands, protects, translates and converts information from documents, images, audio and video, through one API and one web workspace.

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688.svg)
![Next.js 16](https://img.shields.io/badge/frontend-Next.js%2016-000000.svg)
![Status: alpha](https://img.shields.io/badge/status-alpha-orange.svg)

[Features](#features) · [Quick start](#quick-start) · [Architecture](#architecture) · [API](#api) · [Configuration](#configuration) · [Development](#development) · [Roadmap](#roadmap)

</div>

---

## Overview

Upload a file, or import one from S3, MinIO or a URL. Then choose what should happen to it: OCR, PII detection, redaction, translation, object detection, transcription or format conversion. You can run single engines, or compose them into workflows and run those across batches of documents. Every output is a versioned, traceable artifact linked back to the page and position it came from.

ProDoc is **API-first and model-independent**. Each capability is a pluggable engine, and each engine can use several providers: local open-source models, cloud OCR APIs, or vision-language models such as Claude or any OpenAI-compatible endpoint (vLLM, Ollama, SGLang).

> **Status:** alpha. The core platform and all eight engines work end to end and are covered by tests. APIs may still change before 1.0.

## Features

| Module | What it does |
|---|---|
| **OCR & extraction** | Text layer extraction with word-level boxes, headings, tables, image regions and metadata. OCR for scanned pages through Tesseract, RapidOCR, PaddleOCR, EasyOCR, docTR, Google Vision, Azure Document Intelligence, AWS Textract, Mistral OCR or vision-language models |
| **Classification** | Document type detection (invoice, contract, resume, research paper, letter, form, …) |
| **PII & redaction** | Validated detectors for emails, phones, cards (Luhn), Aadhaar (Verhoeff), PAN, IBAN, SSN and more. Human review before redaction. **True redaction** removes the underlying text, vector graphics and image pixels, scrubs metadata, and re-extracts the output to verify nothing leaked |
| **Translation** | Layout-preserving translation of PDFs and images, translated subtitles for transcripts, and glossary support, via Claude, OpenAI-compatible models or local NLLB |
| **Visual intelligence** | Open-vocabulary object detection, page descriptions, face and ID-document detection, chart summaries, embedded-image extraction, and annotated PDF/PNG output |
| **Audio & video** | Whisper transcription (local or any OpenAI-compatible endpoint) with SRT/VTT/TXT output, chunking for long recordings, ffmpeg probing, and scene or interval keyframes |
| **Conversion** | DOCX, Markdown, HTML, JSON, EPUB, TXT, searchable PDF (invisible OCR text layer), and Office → PDF via LibreOffice |
| **Workflows** | DAG pipelines with dependencies, retries and templates, executed per document or in batches, with a visual builder (Studio) |
| **Data infrastructure** | Collections; S3 / MinIO / R2 / B2, local-folder and URL connections with browsing and import; a versioned artifact store with lineage; storage usage reporting |
| **Platform** | Workspaces, API keys, encrypted provider credentials, an engine registry, and module dashboards |

### Design principles

1. **Originals are never modified.** Every transformation produces a new, versioned artifact.
2. **Traceability.** Every extracted block and entity keeps its page number and bounding box.
3. **Human in the loop.** Detected PII is reviewed before it is redacted.
4. **No vendor lock-in.** Providers are swappable per engine and per job.
5. **Asynchronous by default.** Every operation returns a job; large and batch workloads never block the API.
6. **Reproducibility.** Each result records the engine version, provider, model and configuration that produced it.

## Quick start

### Prerequisites

| Requirement | Notes |
|---|---|
| [Conda](https://docs.conda.io/) (or Python 3.11+) | Backend environment |
| Node.js 20+ and npm | Web workspace |
| `ffmpeg` | Optional: audio and video |
| `libreoffice` | Optional: Office → PDF conversion |
| `tesseract` | Optional: Tesseract OCR provider |

### 1. Backend

```bash
cd backend
conda env create -f environment.yml      # creates the Prodoc_env environment
conda activate Prodoc_env
uvicorn prodoc.main:app --reload         # API on http://localhost:8000, docs at /docs
```

By default ProDoc uses SQLite and local disk under `backend/data/`, with a job worker embedded in the API process. No other services are required.

### 2. Web workspace

```bash
cd frontend
npm install
npm run dev                              # http://localhost:3000, proxies /api to :8000
```

> On Linux, if `next dev` fails with *"OS file watch limit reached"*, raise the inotify limit
> (`echo fs.inotify.max_user_watches=524288 | sudo tee /etc/sysctl.d/60-inotify.conf && sudo sysctl --system`)
> or run `npm run dev:poll` instead.

### 3. Process your first document

Open http://localhost:3000, drop in a PDF and choose the **Secure Document** template. Or use the API:

```bash
curl -F file=@invoice.pdf -F template=secure_document http://localhost:8000/api/v1/documents
```

This runs OCR → classification → PII detection → redaction, and produces a verified, redacted PDF.

## Architecture

```mermaid
flowchart LR
    UI["Web workspace<br/>Next.js"] -->|REST| API
    SDK["API clients<br/>curl / SDKs"] -->|REST + API key| API

    subgraph Backend["ProDoc backend (FastAPI)"]
        API["REST API<br/>documents · jobs · workflows<br/>artifacts · connections"]
        RUN["Job runner<br/>DAG · retries · recovery"]
        ENG["Engine registry<br/>ocr · classify · pii · redact<br/>translate · vision · media · convert"]
        ART["Artifact manager<br/>versioning · lineage"]
        API --> RUN --> ENG --> ART
    end

    ENG -->|providers| PROV["Local models · Cloud OCR<br/>Claude · OpenAI-compatible"]
    ART --> OBJ[("Object storage<br/>local · S3 / MinIO")]
    API --> DB[("PostgreSQL / SQLite<br/>metadata · jobs · artifacts")]
    CONN["Connectors<br/>S3 · local · HTTP"] --> API
```

Four foundations keep the platform extensible:

- **ProDoc Document Model.** A canonical JSON representation of pages, blocks, words, boxes, entities and processing history. Every engine reads it and adds to it.
- **Pluggable engine registry.** Each engine declares its inputs, outputs, capabilities, providers and config schema. The UI and API discover engines from the registry.
- **Durable job runner.** Database-backed, with DAG dependencies, retries, per-document serialization and crash recovery. It is designed to be swapped for Temporal or Ray at scale.
- **Unified artifact layer.** Metadata lives in the database; bytes live in any storage connection. Every artifact is versioned and records what it was derived from.

The full product and architecture plan is in [`plan.md`](plan.md).

## API

Interactive OpenAPI documentation is served at **`/docs`**. The main resources:

| Resource | Endpoints |
|---|---|
| Documents | `POST/GET /api/v1/documents`, `/{id}`, `/{id}/preview`, `/{id}/model`, `/{id}/artifacts`, `POST /documents/import-url` |
| Processing | `GET /api/v1/engines`, `POST /api/v1/process/{engine_id}` |
| Jobs | `GET /api/v1/jobs`, `/{id}`, `/{id}/result`, `POST /{id}/retry` |
| Workflows | `GET /api/v1/workflows/templates`, CRUD `/api/v1/workflows`, `POST /{id}/execute`, `/executions/{id}` |
| Artifacts | `GET /api/v1/artifacts`, `/search`, `/{id}/download`, `/{id}/versions`, `/{id}/dependencies`, `GET /api/v1/storage/usage` |
| Providers | `GET /api/v1/ocr/providers`, CRUD `/api/v1/integrations`, `POST /{id}/test` |
| Data | CRUD `/api/v1/collections`, CRUD `/api/v1/connections`, `/{id}/browse`, `/{id}/import` |
| Platform | `GET /api/v1/modules`, CRUD `/api/v1/api-keys` |

**Example:** run an engine on an uploaded document, then fetch the result.

```bash
# Upload
DOC=$(curl -s -F file=@scan.pdf http://localhost:8000/api/v1/documents | jq -r .id)

# OCR with a specific provider, re-OCRing every page
JOB=$(curl -s -X POST http://localhost:8000/api/v1/process/ocr \
  -H 'Content-Type: application/json' \
  -d "{\"document_id\": \"$DOC\", \"provider\": \"rapidocr\", \"config\": {\"ocr_mode\": \"force\"}}" | jq -r .id)

# Poll the job, then read the Document Model
curl -s http://localhost:8000/api/v1/jobs/$JOB | jq .status
curl -s http://localhost:8000/api/v1/documents/$DOC/model | jq '.pages[0].blocks[0]'
```

**Authentication.** Create a key in the workspace (**API & keys**) or with `POST /api/v1/api-keys`, then send `Authorization: Bearer pdk_…`. Set `PRODOC_REQUIRE_API_KEY=true` to make keys mandatory.

## Configuration

All backend settings are environment variables with the `PRODOC_` prefix. They can also be placed in `backend/.env` (see [`backend/.env.example`](backend/.env.example)).

| Variable | Default | Description |
|---|---|---|
| `PRODOC_DATABASE_URL` | `sqlite:///./data/prodoc.db` | Database URL, e.g. `postgresql+psycopg://…` |
| `PRODOC_STORAGE_BACKEND` | `local` | `local` or `s3` (S3, MinIO, R2, B2) |
| `PRODOC_S3_ENDPOINT_URL` / `_BUCKET` / `_ACCESS_KEY` / `_SECRET_KEY` | — | Object storage settings when using `s3` |
| `PRODOC_SECRET_KEY` | generated dev key | Fernet key that encrypts provider and connection credentials. **Set this in production** |
| `PRODOC_REQUIRE_API_KEY` | `false` | Reject unauthenticated `/api` requests |
| `PRODOC_RUN_WORKER_IN_API` | `true` | Embedded worker. Set `false` and run `python -m prodoc.worker` to scale workers separately |
| `PRODOC_WORKER_CONCURRENCY` | `2` | Concurrent jobs per worker |
| `PRODOC_LOCAL_CONNECTION_ROOTS` | *(empty)* | Comma-separated folders that local-folder connections may read |
| `PRODOC_ALLOW_PRIVATE_URLS` | `false` | Allow URL imports from private network addresses |
| `PRODOC_OCR_DPI` | `200` | Render resolution for OCR |

The frontend reads `PRODOC_API_URL` (default `http://localhost:8000`) when `next dev` or `next build` starts.

### Model providers

Providers that need credentials are configured as **integrations** under *Models & providers*, or through `/api/v1/integrations`. Secrets are encrypted at rest and never returned by the API. Local engines appear automatically once installed:

```bash
pip install -e "./backend[ocr-paddle]"   # also: ocr-rapid, ocr-easy, ocr-doctr, vision-yolo,
                                         #       media-whisper, translate-local, convert, s3, postgres
```

## Project structure

```
ProDoc/
├── backend/                 FastAPI service (Python)
│   ├── prodoc/
│   │   ├── api/             REST routers
│   │   ├── engines/         ocr · classification · pii · translation · vision · media · conversion
│   │   ├── ocr/             OCR provider framework (local, cloud, VLM)
│   │   ├── orchestration/   job runner and workflows
│   │   ├── artifacts/       artifact manager
│   │   ├── storage/         object storage connectors
│   │   ├── connectors/      data-source connectors (S3, local, HTTP)
│   │   ├── models/          SQLAlchemy tables
│   │   └── schemas/         Document Model and API schemas
│   └── tests/               pytest suite
├── frontend/                Next.js web workspace (TypeScript, Tailwind)
├── plan.md                  product and architecture plan
└── app.py                   legacy prototype (PDF translator, superseded by the translate engine)
```

## Development

```bash
# Backend tests
cd backend && conda activate Prodoc_env && python -m pytest

# Frontend checks
cd frontend && npm run lint && npx next build
```

The test suite covers the full pipeline end to end, including real OCR, redaction verification, LibreOffice conversion and ffmpeg media processing. External model APIs are mocked, so tests never need credentials or network access.

**Adding an engine:** subclass `ProcessingEngine`, declare its `EngineInfo`, implement `async process(ctx)`, and register it in `prodoc/engines/registry.py`. It then appears automatically in the API, the workflow builder and the UI. See [`backend/README.md`](backend/README.md) for details.

## Roadmap

- [x] Document ingestion, OCR, layout and table extraction
- [x] PII detection, human review and verified redaction
- [x] Translation, conversion, visual intelligence, audio and video
- [x] Workflow engine with a visual builder
- [x] Connections, collections, artifact lineage, API keys
- [ ] Database migrations (Alembic) and a PostgreSQL-first deployment
- [ ] Scheduled and event-driven sync (S3 events, Google Drive, SharePoint)
- [ ] Temporal / Ray execution backend and Kubernetes Helm charts
- [ ] SSO (Keycloak / OIDC), role-based access control and audit logs
- [ ] Segmentation, logo detection, object tracking and video summarization

## Contributing

Contributions are welcome. Please open an issue to discuss significant changes before submitting a pull request. Make sure `python -m pytest` and `npm run lint && npx next build` pass, and add tests for new behaviour.

## Security

Please report vulnerabilities privately through GitHub's *Report a vulnerability* (Security tab) rather than in public issues. Before any shared deployment:

- set `PRODOC_SECRET_KEY`, and set `PRODOC_REQUIRE_API_KEY=true`;
- run behind TLS.

## License

ProDoc is released under the [Apache License 2.0](LICENSE).
