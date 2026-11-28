# ProDoc — Multimodal Document Processing Platform

**Plan for the ProDoc repo.** This file consolidates the full product concept, modules, architecture, data infrastructure, APIs, technology stack, roadmap and deployment plan.

**Tagline:** Every format. Every insight. One platform.

---

## Table of Contents

**Part I — Product & Core Platform**
1. Product concept
2. Product modules (8 modules)
3. ProDoc Studio (workflow builder)
4. Application UI design
5. Technical architecture
6. Processing engines (independent, common interface)
7. Standardized output — ProDoc Document Model
8. Database design (core)
9. APIs to expose (core)
10. AI models and libraries
11. Development roadmap (5 phases)
12. Deployment on existing infrastructure
13. First five screens
14. Product principles
15. Final product vision & open decisions

**Part II — Complete Platform Architecture & Data Infrastructure**
16. Data Sources & Storage module (Connections)
17. Complete ProDoc architecture
18. Storage Manager — detailed functionality
19. Unified data connector architecture
20. Complete data lifecycle (example)
21. Database schema — additional tables
22. New APIs for the data infrastructure
23. ProDoc Studio — expanded workflow builder
24. Complete navigation structure
25. Complete technology recommendations
26. Recommended implementation phases (10 phases)
27. Final architectural decisions

---

# PART I — PRODUCT & CORE PLATFORM

## 1. Product concept

AI-powered platform. **ProDoc** is a strong, straightforward name. It should be positioned as more than a document converter or OCR application.

**Proposed product definition:**

> **ProDoc is an intelligent content processing platform that extracts, understands, analyzes, transforms and enriches information from documents, images, audio and video.**

The core idea: users upload content, select the operations they need, and ProDoc executes them through configurable AI processing pipelines.

**Example:** a user uploads a 500-page PDF and can:

- Extract all text and tables.
- Identify and redact PII.
- Translate it into another language.
- Extract images and charts.
- Summarize chapters.
- Generate a searchable PDF.
- Export structured JSON.

The same platform should support comics, books, invoices, legal documents, technical diagrams, scanned images, audio recordings and video.

---

## 2. Product modules

The application is divided into eight major modules.

| Module | Purpose |
| --- | --- |
| **Ingestion** | Upload and import content |
| **Extraction** | OCR, tables, metadata |
| **Understanding** | Classification and AI analysis |
| **Transformation** | Translation and conversion |
| **Visual intelligence** | Detection and segmentation |
| **Protection** | PII, redaction and compliance |
| **Automation** | Pipelines and orchestration |
| **Export** | PDF, JSON, DOCX, CSV, EPUB |

*(Product tagline in the UI: **ProDoc — Content Intelligence Workspace**.)*

### Module 1 — Document ingestion

Supported input sources:

| Input type | Formats |
| --- | --- |
| Documents | PDF, DOCX, DOC, TXT, RTF |
| Spreadsheets | XLSX, XLS, CSV |
| Presentations | PPTX, PPT |
| Images | PNG, JPG, JPEG, TIFF, WEBP |
| E-books | EPUB, CBZ, CBR |
| Audio | MP3, WAV, M4A |
| Video | MP4, MOV, MKV |
| Archives | ZIP |

Features:

- Drag-and-drop upload.
- Multiple file upload.
- Folder upload.
- URL-based import.
- Cloud storage integration.
- Document preview.
- Automatic file classification.
- File validation and duplicate detection.

**Important feature: batch processing.** A user should be able to upload 1,000 files and process them together.

### Module 2 — Extraction engine

This is the foundation of ProDoc.

| Capability | Functionality |
| --- | --- |
| OCR | Extract printed text |
| Handwriting OCR | Extract handwritten content |
| Layout detection | Identify paragraphs, columns and headings |
| Table extraction | Extract tables into structured data |
| Formula extraction | Extract mathematical equations |
| Image extraction | Extract embedded images |
| Metadata extraction | Author, dates, page count and properties |
| Barcode / QR extraction | Decode QR codes and barcodes |
| Signature detection | Identify signature regions |
| Document structure | Build a hierarchy of pages, sections and paragraphs |

**Particularly important:** every extracted text block should retain its original **page number and bounding box**. This allows ProDoc to highlight the original text when a user clicks on an extraction result.

### Module 3 — Document understanding

This is where ProDoc becomes intelligent rather than simply extracting text.

Capabilities:

- Document classification: invoice, contract, book, resume, research paper, etc.
- Entity extraction: names, companies, locations, dates, amounts.
- Semantic understanding: understand the meaning of paragraphs.
- Relationship extraction: identify relationships between people, organizations and events.
- Document summarization.
- Question answering over entire documents.
- Contradiction detection between documents.
- Key-point extraction.
- Sentiment and tone analysis.
- Topic and keyword identification.
- Document comparison and change detection.

**Example:** upload two versions of a contract. ProDoc identifies changed clauses, removed conditions, modified amounts and new obligations.

### Module 4 — PII and security

This should be a **dedicated module**, not just an OCR feature.

| Feature | Example |
| --- | --- |
| PII detection | Name, email, phone number |
| Government ID detection | Aadhaar, PAN, passport |
| Financial data detection | Bank account, card number |
| Redaction | Permanently remove sensitive information |
| Masking | Replace values with `XXXXXX` |
| Anonymization | Replace personal identities with synthetic labels |
| Confidentiality detection | Identify internal or confidential content |
| Sensitive image detection | Detect faces, identity documents and other sensitive regions |

Useful workflow:

1. Upload document.
2. Run OCR.
3. Detect sensitive entities.
4. Highlight their original positions.
5. Let the user review detected entities.
6. Apply redaction.
7. Export a sanitized document.

> **Important:** redaction must remove the underlying content, not merely draw a black rectangle over it.

### Module 5 — Translation and transformation

This could become one of ProDoc's differentiating features.

**Document translation**

- PDF translation.
- DOCX translation.
- Multilingual translation.
- Preserve formatting and layout.
- Preserve tables, headings and footnotes.
- Translate selected paragraphs or entire documents.

**Comic and manga translation**

- Detect comic panels.
- Detect speech bubbles.
- Extract dialogue.
- Detect text direction.
- Translate dialogue.
- Remove original text.
- Re-render translated dialogue in the speech bubbles.
- Preserve the original artwork.

**Content conversion**

- PDF to DOCX.
- PDF to Markdown.
- PDF to HTML.
- PDF to JSON.
- PDF to EPUB.
- Images to searchable PDF.
- Scanned books to digital books.

### Module 6 — Visual intelligence

This module should work with both standalone images and images embedded inside documents.

Capabilities:

1. Object detection.
2. Object counting.
3. Image segmentation.
4. Face detection.
5. Logo detection.
6. Chart detection.
7. Graph interpretation.
8. Diagram understanding.
9. Flowchart extraction.
10. Handwritten annotation detection.
11. Image quality assessment.
12. Image similarity and duplicate detection.

**Particularly useful: visual annotation.** For example, upload an engineering PDF and ask:

> Identify all transformers, switches and circuit breakers. Highlight them and generate a table with their page numbers and locations.

ProDoc should return both an **annotated PDF** and **structured extraction results**.

### Module 7 — Audio and video intelligence

Expands ProDoc beyond conventional document processing.

| Feature | Description |
| --- | --- |
| Speech transcription | Convert audio into text |
| Speaker diarization | Identify different speakers |
| Language detection | Identify spoken languages |
| Audio translation | Translate spoken content |
| Subtitle generation | Generate SRT/VTT files |
| Video summarization | Summarize video content |
| Scene detection | Detect scene transitions |
| Object tracking | Track objects across video frames |
| Frame extraction | Extract important frames |
| Audio-video synchronization | Connect transcripts to video timestamps |

**Example:** upload a two-hour recorded meeting and get transcripts, speakers, timestamps, action items and a translated version.

### Module 8 — Export and reporting

The output should be as important as the processing itself.

| Output | Usage |
| --- | --- |
| Searchable PDF | Searchable original document |
| Annotated PDF | Highlights, boxes and comments |
| Redacted PDF | Sanitized document |
| Translated PDF | Localized document |
| DOCX | Editable document |
| Markdown | Developer and knowledge workflows |
| JSON | Structured information |
| CSV / XLSX | Extracted tables |
| EPUB / CBZ | Digital books and comics |
| SRT / VTT | Video subtitles |

Also add a **visual comparison interface** to compare original and processed documents side by side.

---

## 3. The most important feature: ProDoc Studio

Rather than making users navigate eight different modules every time, introduce a central workspace called **ProDoc Studio**. This is where users compose processing operations via a visual workflow builder.

```
       Upload PDF
           |
           v
       Document OCR
           |
           v
     Document Classification
           |
      +----+-----+
      |          |
      v          v
  PII Detect   Translation
      |          |
      v          v
  PII Review  Translate EN
      |          |
      +-----+----+
            |
            v
       Summarization
            |
            v
       Export PDF
```

Users should be able to:

- Add processing nodes.
- Connect nodes.
- Execute nodes sequentially or in parallel.
- Configure individual models.
- Add conditional branches.
- Preview intermediate results.
- Retry failed operations.
- Save workflows as templates.
- Schedule recurring processing.
- Run workflows against multiple documents.

### Prebuilt workflow templates

| Template | Pipeline |
| --- | --- |
| Secure Document | OCR → PII detection → Redaction |
| Book Digitizer | OCR → Layout → Translation → EPUB |
| Comic Translator | Panel detection → OCR → Translation → Rendering |
| Research Analyzer | OCR → Extraction → Summarization → Citation extraction |
| Invoice Processor | Classification → OCR → Field extraction → Validation |
| Legal Analyzer | OCR → Clause extraction → Comparison → Risk analysis |
| Video Transcriber | Audio extraction → Transcription → Translation → Subtitles |

The workflow builder could eventually become the most important part of ProDoc.

---

## 4. Application UI design

Use a clean, professional SaaS interface with a persistent left sidebar and a central workspace.

**Initial sidebar concept:**

- **WORKSPACE:** Overview, Documents, Studio, Extraction, Translation, Privacy, Vision, Media
- **MANAGE:** Jobs, Templates, Settings

**Overview screen concept** — "Your content processing workspace":

- **Upload your content** — PDF, DOCX, images, books, audio and video · Drag and drop
- Stats: **128** Documents · **96** Processed · **4** Running jobs · **12** Saved workflows
- **Recent activity:** `Research_Paper.pdf` — OCR and extraction — Done; `Comic_Book.cbz` — Translation — Running
- *(Illustrative dashboard concept — sample metrics and activity.)*

**Full sidebar structure:**

1. Overview
2. Documents
3. Processing Studio
4. OCR & Extraction
5. Translation
6. Privacy & Redaction
7. Visual Intelligence
8. Audio & Video
9. Processing Jobs
10. Workflow Templates
11. Models & Providers
12. API & Developer Settings

*(The expanded navigation including data infrastructure is in Section 24.)*

---

## 5. Technical architecture

Build ProDoc as a **modular backend with independent processing engines**. Since you already have experience with Kubernetes, KubeRay, Ray Serve, APISIX, PostgreSQL and MinIO, reuse much of that infrastructure rather than starting from scratch.

### Proposed architecture (layers)

1. **Frontend** — React / Next.js · TypeScript · PDF viewer · Workflow editor
2. **APISIX API Gateway** — Authentication · Rate limiting · Routing · API keys
3. **ProDoc Backend Services** — Document API, Workflow API, Processing API, Job Manager, Model Registry, Export API
4. **Orchestration layer**
   - Workflow Engine — Dependencies · Parallelism · Retries · Scheduling
   - Task Queue / Job State — Pending · Running · Completed · Failed
5. **Processing engines — Ray workers** — OCR Engine, PII Engine, Translation Engine, Vision Engine, Audio Engine, Document AI Engine, Conversion Engine, Summarization Engine
6. **PostgreSQL** — Metadata, workflows, jobs and results
7. **MinIO / S3** — Original files, intermediate data and outputs

### Recommended technology choices

| Layer | Technology |
| --- | --- |
| Frontend | Next.js + React + TypeScript |
| UI | Tailwind CSS + shadcn/ui |
| Document viewer | PDF.js |
| Workflow editor | React Flow |
| Backend | Python + FastAPI |
| API Gateway | APISIX |
| Orchestration | Temporal |
| Distributed execution | Ray / Ray Serve |
| Database | PostgreSQL |
| Object storage | MinIO / S3 |
| Cache | Valkey |
| Search | OpenSearch |
| Vector search | Qdrant or pgvector |
| Authentication | Keycloak / OIDC |
| Deployment | Kubernetes + Helm |

> **Important distinction:** use Ray for distributed processing and compute-heavy tasks, **not** as your only workflow state manager. Temporal can manage durable workflow state, retries, timeouts and recovery. You can also start with a simpler database-backed job runner before introducing Temporal.

---

## 6. Build each processing engine independently

This is probably the most important architectural decision. Every engine should expose a **common interface**.

```python
class ProcessingEngine:
    def get_capabilities(self):
        pass

    def validate_input(self, input_data):
        pass

    async def process(self, input_data, config):
        pass

    def get_result(self):
        pass
```

Implement engines independently. **Repository layout:**

```
prodoc/
│
├── frontend/
│
├── backend/
│   ├── api/
│   │   ├── documents.py
│   │   ├── workflows.py
│   │   ├── processing.py
│   │   ├── jobs.py
│   │   └── exports.py
│   │
│   ├── engines/
│   │   ├── ocr/
│   │   ├── pii/
│   │   ├── translation/
│   │   ├── vision/
│   │   ├── audio/
│   │   ├── document_ai/
│   │   └── conversion/
│   │
│   ├── orchestration/
│   ├── models/
│   ├── storage/
│   ├── schemas/
│   └── core/
│
├── workers/
│   ├── ray_workers/
│   └── model_workers/
│
├── workflows/
│   ├── secure_document.py
│   ├── book_translation.py
│   └── invoice_processing.py
│
├── deployment/
│   ├── kubernetes/
│   └── helm/
│
└── tests/
```

### Engine registry

Introduce a registry that discovers available processing engines. Example entry:

```json
{
  "engine_id": "ocr",
  "name": "OCR Engine",
  "version": "1.0.0",
  "input_types": ["pdf", "png", "jpg"],
  "output_types": ["structured_json"],
  "capabilities": [
    "text_extraction",
    "layout_detection",
    "handwriting_recognition"
  ],
  "configurable": true
}
```

This allows the frontend to dynamically display available operations instead of hardcoding every feature.

Later, support **multiple providers for the same engine**:

```
OCR Engine
 ├── PaddleOCR
 ├── Tesseract
 ├── Mistral OCR
 └── Google Document AI
```

The user selects a preferred provider, or ProDoc selects one automatically based on the file, quality requirements and cost.

---

## 7. Standardize the processing output — ProDoc Document Model

Don't let each engine return completely different output structures. OCR, PII detection and translation should all understand a common document representation: the canonical internal format **`ProDoc Document Model`**.

```json
{
  "document_id": "doc_001",
  "file": {
    "name": "research.pdf",
    "type": "application/pdf"
  },
  "pages": [
    {
      "page_number": 1,
      "width": 1200,
      "height": 1600,
      "blocks": [
        {
          "block_id": "block_001",
          "type": "paragraph",
          "text": "Research document content",
          "bbox": [100, 120, 800, 220],
          "confidence": 0.98,
          "metadata": {
            "language": "en"
          }
        }
      ]
    }
  ]
}
```

Other engines enrich this model:

- **PII engine** adds detected entities and sensitive-region annotations.
- **Translation engine** adds translated text alongside original text.
- **Vision engine** adds detected objects and segmentation masks.
- **Classification engine** adds document type and classification confidence.
- **Extraction engine** adds tables, fields and structured entities.

This makes it possible to combine engines and maintain references to the original document locations.

---

## 8. Database design (core)

Start with these core entities:

| Table | Purpose |
| --- | --- |
| `users` | User accounts |
| `workspaces` | Teams and workspaces |
| `documents` | Uploaded file metadata |
| `document_pages` | Page-level information |
| `document_blocks` | Extracted text and layout |
| `processing_engines` | Registered capabilities |
| `processing_jobs` | Individual processing executions |
| `processing_results` | Engine outputs |
| `workflows` | Saved workflow definitions |
| `workflow_versions` | Workflow history |
| `workflow_executions` | Workflow execution records |
| `workflow_tasks` | Individual task state |
| `artifacts` | Generated output references |
| `model_providers` | Model and provider configurations |

- Keep binary files in **MinIO**, not PostgreSQL. Store their object keys, checksums and metadata in PostgreSQL.
- Maintain separate records for **original documents**, **intermediate artifacts** and **final outputs**.

*(Additional data-infrastructure tables are in Section 21.)*

---

## 9. APIs to expose (core)

Four groups.

**Document management**

```
POST   /api/v1/documents
GET    /api/v1/documents
GET    /api/v1/documents/{document_id}
DELETE /api/v1/documents/{document_id}
GET    /api/v1/documents/{document_id}/preview
```

**Processing**

```
POST /api/v1/process/ocr
POST /api/v1/process/pii
POST /api/v1/process/translate
POST /api/v1/process/vision
POST /api/v1/process/transcribe
POST /api/v1/process/summarize
POST /api/v1/process/convert
```

**Workflow management**

```
POST /api/v1/workflows
GET  /api/v1/workflows
PUT  /api/v1/workflows/{workflow_id}
POST /api/v1/workflows/{workflow_id}/execute
GET  /api/v1/workflows/{workflow_id}/executions
```

**Job management**

```
GET  /api/v1/jobs
GET  /api/v1/jobs/{job_id}
GET  /api/v1/jobs/{job_id}/result
POST /api/v1/jobs/{job_id}/retry
```

**Asynchronous execution:** use async execution for large documents and batch processing. Return a job ID immediately, then expose progress through polling or WebSocket/SSE updates.

*(Data-infrastructure APIs are in Section 22.)*

---

## 10. Which AI models and libraries to use

Don't build every capability from scratch. Build ProDoc's orchestration and user experience, then integrate existing engines.

| Capability | Recommended starting technology |
| --- | --- |
| OCR | PaddleOCR |
| Document parsing | Docling |
| Advanced OCR | Mistral OCR |
| PII detection | Microsoft Presidio |
| Object detection | YOLO |
| Open-vocabulary detection | Grounding DINO |
| Segmentation | SAM 2 |
| Translation | NLLB / translation APIs |
| Audio transcription | Whisper / faster-whisper |
| Video processing | FFmpeg |
| Document intelligence | Vision-capable LLMs |
| PDF manipulation | PyMuPDF |
| Comic text removal | OpenCV + inpainting models |
| Document conversion | LibreOffice headless |
| Semantic search | Qdrant / pgvector |

**Provider abstraction** — so you can switch between open-source models, hosted APIs and your own deployed models. Example for translation:

```
Translation Engine
       |
       v
Translation Provider Interface
       |
       +---- Local NLLB
       |
       +---- Hosted Translation API
       |
       +---- LLM Translation
       |
       +---- Custom Model
```

This prevents ProDoc from becoming dependent on one AI vendor.

---

## 11. Development roadmap (initial 5 phases)

Build incrementally. Don't try to implement all 28 capabilities at once.

### Phase 1 · MVP — Document processing foundation
- User authentication and workspace.
- Upload documents and images.
- PDF preview.
- OCR and layout extraction.
- PII detection.
- Document classification.
- Searchable PDF generation.
- Job tracking and processing history.

**Goal:** a functional document-processing product.

### Phase 2 — Intelligent document processing
- Table and structured data extraction.
- Document summarization.
- Document question answering.
- Translation.
- PDF to DOCX / Markdown / JSON.
- Document comparison.
- Redaction and annotation.

**Goal:** make ProDoc useful for real enterprise workflows.

### Phase 3 — Visual and multimodal processing
- Object detection.
- Image segmentation.
- Diagram understanding.
- Comic and manga translation.
- Book digitization.
- Audio transcription.
- Video intelligence.

**Goal:** expand beyond traditional documents.

### Phase 4 — ProDoc Studio
- Visual workflow builder.
- Reusable pipelines.
- Parallel execution.
- Conditional workflows.
- Batch processing.
- Custom engine registration.
- API access and integrations.

**Goal:** turn ProDoc into a platform rather than a collection of tools.

### Phase 5 — Enterprise platform
- Multi-tenant workspaces.
- Role-based access.
- Audit trails.
- Usage metering and billing.
- Model cost management.
- Private deployments.
- Retention and data governance policies.

*(The consolidated 10-phase plan including data infrastructure is in Section 26.)*

---

## 12. Deployment on existing infrastructure

For initial deployment, reuse the existing **K3s/KubeRay** environment.

**Practical consideration:** the laptop cluster has **16 CPUs and approximately 23 GB RAM**. Don't deploy every model as a permanently running service. Make heavy processing workers **on-demand**, **limit concurrency**, and **use external inference APIs** where appropriate.

Suggested initial deployment:

| Kubernetes workload | Responsibility |
| --- | --- |
| `prodoc-frontend` | Web interface |
| `prodoc-api` | FastAPI backend |
| `prodoc-worker` | Lightweight processing |
| `prodoc-ray-cluster` | Distributed processing |
| `prodoc-postgres` | Application metadata |
| `prodoc-minio` | File and artifact storage |
| `prodoc-valkey` | Cache |
| `prodoc-temporal` | Workflow orchestration |
| `prodoc-search` | Document indexing |

Keep the API service **independent of model execution**. A user should still be able to upload and manage documents when an OCR worker is unavailable.

---

## 13. What to build first: the first five screens

1. **Dashboard** — upload documents, see recent activity, processing statistics and saved workflows.
2. **Document Workspace** — original document on the left, extracted content and AI results on the right. Click text to highlight its original location.
3. **Processing Studio** — drag-and-drop processing nodes and construct custom pipelines.
4. **Processing Jobs** — monitor execution status, processing time, errors, retries and generated artifacts.
5. **Engine Marketplace** — browse, configure and enable processing engines and their underlying providers.

---

## 14. Product principles (from day one)

1. **Original document preservation:** never modify the original uploaded file. All transformations create new versions or artifacts.
2. **Traceability:** every extracted field should be traceable to its original page and location.
3. **Human review:** allow users to correct OCR, PII, translation and detection results.
4. **Model independence:** users should not be locked into one OCR or AI provider.
5. **Asynchronous execution:** support large documents, batch jobs and long-running workflows.
6. **Security:** tenant isolation, encrypted storage, access controls and audit logs.
7. **Reproducibility:** record the engine version, model, configuration and processing parameters used for each execution.

---

## 15. Final product vision & open decisions

# ProDoc — *Every format. Every insight. One platform.*

**Three fundamental layers:**

- **Process:** OCR, transcription, detection, extraction.
- **Understand:** classification, reasoning, summarization, knowledge extraction.
- **Transform:** translation, redaction, annotation, conversion and enrichment.

Everything accessible through a single UI, APIs and customizable workflows.

### Decisions to establish before implementation

One architectural decision will influence almost everything else.

**1. How do users access ProDoc?**
- UI-first SaaS application
- API-first developer platform
- Both — UI + API platform

**2. Deployment model?**
- Self-hosted on Kubernetes
- Cloud SaaS
- Hybrid cloud + on-premise

**3. AI execution strategy?**
- Open-source models only
- External AI APIs only
- Hybrid — open-source models + external AI APIs

**4. Development approach?**
- Build MVP first
- Build the complete foundation, then add engines incrementally
- Finalize ProDoc architecture

> **Recommendation:** make ProDoc an **API-first, UI-enabled platform with modular processing engines**. That gives a product that can eventually serve end users, developers, enterprises and other AI applications through the same underlying processing infrastructure.

---

# PART II — COMPLETE PLATFORM ARCHITECTURE & DATA INFRASTRUCTURE

ProDoc should have its own **Data Sources & Storage Management layer** that lets users configure where original documents come from, where intermediate artifacts are stored, where processing results go, and how they are retrieved.

ProDoc therefore becomes four things:

1. A multimodal content processing platform.
2. An AI-powered document intelligence platform.
3. A workflow orchestration platform.
4. A unified content storage, retrieval and integration platform.

**Example:** a user could:

- Read documents from AWS S3.
- Process them using OCR and PII detection.
- Store extracted text in PostgreSQL.
- Store embeddings in Qdrant.
- Save translated PDFs in Azure Blob Storage.
- Send structured output to MongoDB.
- Retrieve all artifacts using a single ProDoc API.

The user shouldn't need to understand which processing engine or storage provider is involved.

---

## 16. New ProDoc module: Data Sources & Storage (Connections)

Core platform capability. Add a dedicated section called **Connections** in the main navigation. It supports five categories.

### A. Object storage providers

For original documents, intermediate files, generated PDFs, images, videos and other artifacts.

| Provider | Integration | Purpose |
| --- | --- | --- |
| Amazon S3 | S3 API | Cloud object storage |
| MinIO | S3-compatible API | Self-hosted object storage |
| Azure Blob Storage | Azure SDK | Cloud object storage |
| Google Cloud Storage | GCS SDK | Cloud object storage |
| Cloudflare R2 | S3-compatible API | Cost-efficient object storage |
| Backblaze B2 | S3-compatible API | Object storage |
| Local filesystem | Filesystem adapter | Development and private deployments |
| SFTP | SFTP adapter | Enterprise file exchange |

Features:

- Configure multiple storage connections.
- Select a default storage provider.
- Configure buckets and prefixes.
- Upload and download files.
- Multipart uploads.
- Generate signed URLs.
- Configure retention and lifecycle policies.
- Replicate or move artifacts between storage providers.
- Storage usage monitoring.
- Versioning and checksum validation.

### B. Database integrations

Databases should be selectable depending on the kind of data being stored.

| Database | Type | ProDoc usage |
| --- | --- | --- |
| PostgreSQL | Relational | Documents, metadata, jobs and workflows |
| MySQL | Relational | External business data |
| MongoDB | Document | Flexible extracted JSON |
| MariaDB | Relational | Existing application databases |
| Microsoft SQL Server | Relational | Enterprise data |
| Oracle Database | Relational | Enterprise integrations |
| SQLite | Embedded | Local or lightweight deployments |
| Redis / Valkey | Key-value | Cache and temporary processing state |
| Elasticsearch / OpenSearch | Search | Full-text indexing and search |
| Qdrant | Vector | Semantic document retrieval |
| Milvus | Vector | Large-scale vector search |
| Weaviate | Vector | Semantic retrieval |
| Neo4j | Graph | Knowledge graphs and entity relationships |

Important architectural distinction:

- PostgreSQL can be ProDoc's internal **system-of-record** database.
- External databases should be treated as **user-configured destinations and sources**.
- Qdrant and other vector stores should handle **semantic indexing**, not replace the document metadata database.

### C. Enterprise content repositories

Important because businesses often already store documents in existing systems.

| Integration | Purpose |
| --- | --- |
| Google Drive | Read and process user documents |
| Microsoft SharePoint | Enterprise document processing |
| OneDrive | File ingestion |
| Dropbox | Cloud file ingestion |
| Box | Enterprise content management |
| Nextcloud | Self-hosted document repository |
| SFTP servers | Automated file exchange |
| WebDAV | Remote file access |

### D. Data ingestion sources

ProDoc should also support pulling content from sources other than file uploads:

- HTTP/HTTPS URLs.
- REST APIs.
- Webhooks.
- Email attachments.
- Database queries.
- Message queues.
- Kafka topics.
- RabbitMQ queues.
- Scheduled folder scanning.
- Cloud storage event notifications.

Example: an external application can send a document to ProDoc through an API, or ProDoc can automatically process newly uploaded objects in an S3 bucket.

### E. Data destinations and exports

After processing, users choose where results go:

- Original object storage.
- Different object storage provider.
- PostgreSQL / MySQL.
- MongoDB.
- OpenSearch.
- Qdrant.
- Google Drive / SharePoint.
- REST API endpoint.
- Webhook.
- Kafka / RabbitMQ.
- Download as PDF, JSON, CSV, DOCX, EPUB or ZIP.

---

## 17. Complete ProDoc architecture

Target architecture for the full product: **ProDoc — Universal Content Intelligence Platform** (Web UI · REST APIs · SDKs · Webhooks).

**1. API Gateway & Identity**
- APISIX
- Keycloak / OIDC
- API Key Management
- RBAC / Authorization

**2. Core platform services**
- Document Management
- Connection Manager
- Workflow Manager
- Processing Manager
- Artifact Manager
- Job Manager
- Model Registry
- Audit & Usage

**3. Orchestration layer**
- **Workflow Engine** — DAG execution · Scheduling · Retries · Dependencies
- **Task Queue** — Priority · Routing · Concurrency · Job status

**4. Processing engines** (Ray workers · Model APIs · CPU / GPU execution)
- OCR / ICR
- PII / Redaction
- Translation
- Object Detection
- Image Segmentation
- Document Understanding
- Audio Transcription
- Video Intelligence
- Table Extraction
- Summarization
- Document Conversion
- Knowledge Extraction

**5. Data integration and persistence**
- **Database adapters** — SQL · NoSQL · Vector · Graph
- **Object storage adapters** — S3 · MinIO · Azure · GCS
- **Repository adapters** — Drive · SharePoint · Box
- **Delivery adapters** — REST · Webhooks · Kafka

**6. Unified artifact and retrieval layer**
- Original files · Intermediate artifacts · Extracted data · Search indexes · Final outputs
- One retrieval interface

---

## 18. ProDoc Storage Manager — detailed functionality

A dedicated module with its own dashboard, divided into four sections.

### 18.1 Connections

Users can create and manage external connections. Each connection should have:

- Connection name.
- Provider type.
- Endpoint / hostname.
- Authentication method.
- Credentials or secret reference.
- Region, bucket or database name.
- Connection status.
- Permission scope.
- Health-check status.
- Last successful connection.

Example:

```json
{
  "connection_name": "Production MinIO",
  "provider": "minio",
  "connection_type": "object_storage",
  "configuration": {
    "endpoint": "https://minio.example.com",
    "bucket": "prodoc-documents",
    "region": "ap-south-1"
  },
  "authentication": {
    "type": "access_key"
  }
}
```

> **Security:** never expose credentials in API responses or store plaintext secrets in the configuration JSON. Store secrets in a secrets manager or encrypted credential vault.

### 18.2 Storage policies

Users should be able to configure where different kinds of data are stored.

| Data category | Storage destination |
| --- | --- |
| Original documents | AWS S3 |
| Uploaded images | MinIO |
| Extracted text | PostgreSQL |
| Extracted tables | MongoDB |
| Embeddings | Qdrant |
| Search indexes | OpenSearch |
| Translated documents | Azure Blob |
| Temporary artifacts | Local / ephemeral storage |
| Audit logs | PostgreSQL / external log platform |

Allow policies based on **workspace, document type, processing operation, sensitivity and retention period**.

### 18.3 Artifact management

A particularly important concept: every output generated by ProDoc should be an **independently addressable artifact**.

For a single PDF, you might generate:

```
research-paper.pdf
│
├── original.pdf
├── page-images/
│   ├── page-001.png
│   └── page-002.png
├── extracted/
│   ├── document.json
│   ├── extracted-text.md
│   └── tables.json
├── privacy/
│   ├── pii-report.json
│   └── redacted.pdf
├── translation/
│   ├── translated-en.pdf
│   └── translated-text.json
├── visual/
│   ├── annotated-page-001.png
│   └── detections.json
└── exports/
    └── final-report.zip
```

The artifact manager should support:

- Create artifact.
- Read / download artifact.
- Update artifact metadata.
- Delete artifact.
- List artifacts by document.
- List artifacts by execution.
- Generate temporary signed download URLs.
- Version artifacts.
- Track artifact dependencies.
- Track the processing engine that created them.
- Move or replicate artifacts between storage providers.
- Apply lifecycle and retention policies.

> **Important:** keep the artifact metadata in ProDoc's own database, even when the binary data lives in an external storage provider. This gives a consistent retrieval interface.

### 18.4 Data source synchronization

Support both push and pull integrations.

| Mode | Example |
| --- | --- |
| Manual upload | User uploads a PDF |
| Scheduled sync | Scan Google Drive every hour |
| Event-driven | Process newly uploaded S3 objects |
| Webhook | External application sends a document event |
| Database polling | Retrieve newly created records |
| Queue consumer | Read documents from Kafka |
| API ingestion | An application sends a file through ProDoc API |

For each integration, track **sync cursors, checkpoints, last successful sync, failed records and duplicate detection**.

---

## 19. Unified data connector architecture

Don't create a separate implementation for every storage provider inside business logic. Use an **adapter-based architecture**.

**ProDoc Data Connector Interface** — common configuration, authentication and lifecycle — with adapter families:

- **Object Storage** — S3, MinIO, Azure, GCS, R2
- **Databases** — Postgres, MongoDB, MySQL, SQL Server
- **Repositories** — Drive, SharePoint, Box, Dropbox
- **Search & Knowledge** — OpenSearch, Qdrant, Neo4j
- **Messaging** — Kafka, RabbitMQ, SQS
- **File Transfer** — SFTP, WebDAV, HTTP

### Object storage connector

```python
class ObjectStorageConnector:
    async def connect(self, config):
        pass

    async def upload(self, file, path, metadata=None):
        pass

    async def download(self, path):
        pass

    async def delete(self, path):
        pass

    async def list_objects(self, prefix=None):
        pass

    async def get_metadata(self, path):
        pass

    async def generate_signed_url(self, path, expires_in=3600):
        pass
```

### Database connector

```python
class DatabaseConnector:
    async def connect(self, config):
        pass

    async def read(self, query, parameters=None):
        pass

    async def write(self, table, records):
        pass

    async def execute(self, query, parameters=None):
        pass

    async def health_check(self):
        pass
```

> For production, **split database adapters by database capability**. SQL, document, vector and graph databases don't share the same query semantics. Avoid pretending one generic SQL interface works for all of them.

### Repository connector

```python
class RepositoryConnector:
    async def connect(self, config):
        pass

    async def list_files(self, path=None):
        pass

    async def download_file(self, file_id):
        pass

    async def upload_file(self, file, path):
        pass

    async def get_file_metadata(self, file_id):
        pass
```

Adding another provider should require implementing its adapter, **not changing** the OCR, translation or workflow engines.

---

## 20. Complete data lifecycle (example)

A user connects an AWS S3 bucket containing **10,000 scanned invoices**.

1. **External AWS S3** — 10,000 invoice documents.
2. **ProDoc ingestion connector** — Discovery · Checksum · Deduplication · Import.
3. **Processing workflow** — OCR → Classification → Invoice extraction → PII detection → Validation.
4. Outputs fan out to:
   - **PostgreSQL** — Invoice metadata
   - **MongoDB** — Extracted JSON
   - **MinIO** — Original and redacted PDFs
   - **OpenSearch** — Searchable invoice content
5. **ProDoc unified retrieval API** — retrieve original, extracted data, redacted files and search results.

The same architecture works with Google Drive, SharePoint, databases and other sources.

---

## 21. Database schema — additional tables

Extends the core design in Section 8.

| Table | Responsibility |
| --- | --- |
| `data_connections` | All configured external connections |
| `connection_credentials` | Encrypted secret references |
| `connection_health` | Connection health and test results |
| `storage_buckets` | Registered buckets and containers |
| `storage_policies` | Routing and retention rules |
| `storage_objects` | Object metadata and storage locations |
| `artifacts` | All generated processing artifacts |
| `artifact_versions` | Artifact version history |
| `artifact_dependencies` | Relationships between input and output artifacts |
| `data_sources` | External ingestion sources |
| `data_sync_jobs` | Synchronization execution records |
| `data_sync_checkpoints` | Incremental sync state |
| `data_destinations` | Configured output destinations |
| `data_delivery_jobs` | Result delivery execution |
| `search_indexes` | Document search indexes |
| `vector_indexes` | Embedding index configurations |
| `retention_policies` | Data lifecycle management |

### Example artifact record

```json
{
  "artifact_id": "art_001",
  "document_id": "doc_001",
  "execution_id": "exec_001",
  "artifact_type": "translated_document",
  "format": "pdf",
  "version": 1,
  "storage": {
    "connection_id": "conn_minio",
    "bucket": "prodoc-artifacts",
    "object_key": "workspace-1/doc-001/translated-en.pdf"
  },
  "metadata": {
    "language": "en",
    "page_count": 120,
    "size_bytes": 5242880
  },
  "checksum": "sha256:...",
  "created_at": "2026-11-29T10:00:00Z"
}
```

The database stores the artifact's identity and location. The actual PDF stays in object storage.

Also introduce an **artifact manifest** that records every file generated by a processing execution — useful when a workflow produces dozens of outputs.

---

## 22. New APIs for the data infrastructure

First-class APIs, just like OCR and translation.

### Connection management

```
POST   /api/v1/connections
GET    /api/v1/connections
GET    /api/v1/connections/{connection_id}
PUT    /api/v1/connections/{connection_id}
DELETE /api/v1/connections/{connection_id}

POST   /api/v1/connections/{connection_id}/test
GET    /api/v1/connections/{connection_id}/health
```

### Storage management

```
POST   /api/v1/storage/buckets
GET    /api/v1/storage/buckets
GET    /api/v1/storage/usage
POST   /api/v1/storage/policies
GET    /api/v1/storage/policies
```

### Artifact management

```
POST   /api/v1/artifacts
GET    /api/v1/artifacts
GET    /api/v1/artifacts/{artifact_id}
DELETE /api/v1/artifacts/{artifact_id}

GET    /api/v1/artifacts/{artifact_id}/download
GET    /api/v1/artifacts/{artifact_id}/versions
GET    /api/v1/artifacts/{artifact_id}/dependencies
POST   /api/v1/artifacts/{artifact_id}/replicate
```

### Data source management

```
POST   /api/v1/sources
GET    /api/v1/sources
POST   /api/v1/sources/{source_id}/sync
GET    /api/v1/sources/{source_id}/sync-jobs
```

### Data retrieval

```
GET    /api/v1/documents/{document_id}/artifacts
GET    /api/v1/executions/{execution_id}/artifacts
POST   /api/v1/search
POST   /api/v1/retrieval/query
```

Retrieval should support multiple methods:

- Direct artifact retrieval by ID.
- Document-level retrieval.
- Full-text search.
- Semantic search.
- Metadata filtering.
- Retrieval by processing execution.
- Retrieval by original document and artifact type.

---

## 23. ProDoc Studio — expanded workflow builder

With storage and data sources included, the workflow builder becomes more powerful. Users compose **ingestion, processing, storage and delivery nodes** in the same workflow.

```
       AWS S3 Connector
               |
               v
       Import Documents
               |
               v
           OCR Engine
               |
               v
       Document Classifier
               |
         +-----+------+
         |            |
         v            v
     PII Engine   Translation
         |            |
         v            v
     Redaction    English PDF
         |            |
         +-----+------+
               |
               v
        Artifact Manager
               |
         +-----+------+
         |            |
         v            v
      MinIO       PostgreSQL
   (PDF files)   (Metadata)
         |
         v
      OpenSearch
    (Full-text index)
         |
         v
       Webhook
   (Notify external app)
```

### Additional workflow nodes

| Category | Nodes |
| --- | --- |
| Input | File upload, S3, GCS, SharePoint, API |
| Processing | OCR, PII, translation, vision, transcription |
| Logic | Condition, filter, loop, merge, split |
| Storage | S3, MinIO, Azure, local |
| Database | PostgreSQL, MongoDB, MySQL |
| Search | OpenSearch, Qdrant |
| Delivery | Webhook, REST API, Kafka, email |
| Utility | Delay, retry, validation, error handling |

A workflow can have different input and output providers. It should also support **failure handling, partial results and idempotent retries**.

---

## 24. Complete ProDoc navigation structure

**ProDoc — Multimodal Content Intelligence**

**Workspace**
- Overview
- Documents
- Collections
- Processing Jobs

**Processing**
- OCR & Extraction
- Document Understanding
- PII & Redaction
- Translation
- Visual Intelligence
- Audio & Video
- Conversion

**Automation**
- Processing Studio
- Workflow Templates
- Workflow Executions

**Data Infrastructure**
- Data Sources
- Connections
- Object Storage
- Databases
- Search & Vector Stores
- Artifact Manager
- Storage Policies
- Data Synchronization

**Platform**
- Engine Registry
- Model Providers
- API & SDK
- Usage & Billing
- Audit Logs
- Workspace Settings

---

## 25. Complete technology recommendations

Consolidated stack.

| Component | Recommended technology |
| --- | --- |
| Frontend | Next.js, React, TypeScript |
| UI | Tailwind CSS, shadcn/ui |
| Workflow editor | React Flow |
| Document preview | PDF.js |
| Backend | FastAPI |
| API gateway | APISIX |
| Authentication | Keycloak |
| Authorization | OpenFGA |
| Workflow orchestration | Temporal |
| Distributed processing | Ray / Ray Serve |
| Message broker | RabbitMQ or Kafka |
| Cache | Valkey |
| Primary database | PostgreSQL |
| Document database | MongoDB |
| Object storage | MinIO / S3 |
| Vector database | Qdrant |
| Search engine | OpenSearch |
| Graph database | Neo4j |
| Secrets | HashiCorp Vault / cloud secret manager |
| Monitoring | Prometheus + Grafana |
| Logging | Loki / OpenSearch |
| Tracing | OpenTelemetry |
| Deployment | Kubernetes + Helm |

You don't need to deploy every database on day one. Keep the adapters modular and enable providers as required.

---

## 26. Recommended implementation phases (consolidated)

Development roadmap organized around the complete platform.

| Phase | Deliverable |
| --- | --- |
| 1 | Authentication, workspaces, document upload and preview |
| 2 | PostgreSQL, MinIO and artifact manager |
| 3 | OCR, layout extraction and PII detection |
| 4 | Translation, document understanding and conversion |
| 5 | Connection manager and external storage adapters |
| 6 | Database connectors and search integration |
| 7 | Workflow engine and visual Studio |
| 8 | Object detection, segmentation, audio and video |
| 9 | External repository integrations and synchronization |
| 10 | Enterprise governance, metering and multi-tenancy |

> **Prioritize Phase 2 very early.** A robust artifact manager and storage abstraction will prevent major architectural changes when you add more processing engines.

---

## 27. Final architectural decisions

Keep three concepts separate throughout development.

### 1. Document Manager
Manages original documents, document versions, metadata, ownership and collections.

### 2. Processing Engine
Executes OCR, translation, extraction, vision, audio processing and other AI operations.

### 3. Data & Artifact Manager
Manages external connections, storage, databases, generated artifacts, indexing, retrieval and delivery.

This separation is important: **a document is not the same thing as an artifact, and neither is the same thing as a processing execution.** One document can have multiple executions, each execution can produce multiple artifacts, and each artifact can reside in a different storage provider.

> **Final recommendation:** build ProDoc around a **universal document model**, a **pluggable processing engine registry**, a **durable workflow engine**, and a **unified data/artifact management layer**. These four foundations let the product expand without redesigning it every time a new AI capability or storage provider is introduced.