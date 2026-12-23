# Context Engine

> Full-stack document Q&A prototype using FastAPI, Next.js, PostgreSQL with `pgvector`, hybrid vector + full-text retrieval, Reciprocal Rank Fusion (RRF), cross-encoder reranking, and Groq-hosted LLM generation.

[![GitHub Repository](https://img.shields.io/badge/GitHub-Repository-black?style=flat-square&logo=github)](https://github.com/Shreyansh-kushw/Context-Engine)
![Python](https://img.shields.io/badge/Python-%3E%3D3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Frontend-Next.js_16-black?style=flat-square&logo=next.js)
![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL_16_%2B_pgvector-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)

---

## Project Overview

**Context Engine** lets users upload documents (PDFs, plain-text files, and common raster images), asynchronously parse and index them into PostgreSQL, and ask natural-language questions scoped to that upload job.

It combines:
- Structure-aware document parsing and OCR via **Docling** and **EasyOCR**
- Token-aware chunking with `HybridChunker` (`BAAI/bge-base-en-v1.5` tokenizer, 512-token limit)
- Dense semantic retrieval via `pgvector` cosine distance (indexed with HNSW)
- Sparse keyword retrieval via PostgreSQL English `tsvector` + GIN + `ts_rank_cd`
- Candidate merging with zero-based **Reciprocal Rank Fusion (RRF)**
- Neural reranking with `cross-encoder/ms-marco-MiniLM-L6-v2`
- Answer generation via **LangChain** and **Groq** (`GROQ_MODEL` is configurable)

This is a **prototype** with important caveats: answers can still be incorrect or unsupported despite retrieved context, returned `sources` identify the reranked chunks supplied to the prompt (not validated claim-level citations), and ingestion runs in-process without durable queueing or restart recovery.

---

## Features

### Document Ingestion & Validation
- **Multi-format parsing & OCR:** Supports `.pdf`, `.txt`, `.jpg`, `.jpeg`, `.png`, `.gif`, `.bmp`, `.webp`, `.tiff`, and `.tif`. PDFs use Docling with `PyPdfiumDocumentBackend` and EasyOCR (`do_ocr = True`), batched in 10-page chunks when page count exceeds 10.
- **Upload validation:** Enforces configurable limits on file count (`10`), per-file size (`25 MiB`), total batch/request size (`100 MiB`), PDF page count (`100`), image dimensions (`10,000 × 10,000`), and extracted Markdown size (`10 MiB`). Rejects empty files, unsupported extensions, password-protected/encrypted/malformed/0-page PDFs, corrupted images, and MIME/extension mismatches using header magic-byte checks and an incremental UTF-8 decoder.
- **Structure-aware chunking:** Uses Docling `HybridChunker(merge_peers=True)` with the `BAAI/bge-base-en-v1.5` Hugging Face tokenizer capped at `512` tokens, storing `chunker.contextualize(chunk)` text alongside its 768-dimensional embedding.
- **In-process background ingestion:** Validates uploaded files before registering a single FastAPI `BackgroundTasks` job (`ingestion_pipeline`). Files are staged under `upload_files/{job_id}/{index}/{filename}` (preventing duplicate-basename collisions); validation failures delete the job's staging directory via `shutil.rmtree`, and processed files are unlinked in the ingestion task's `finally` block.

### Retrieval & Generation
- **Hybrid retrieval:** Runs job-scoped dense cosine-distance search (`distance < 0.5`, top 20, with `SET LOCAL hnsw.ef_search = 100`, `SET LOCAL hnsw.iterative_scan = 'strict_order'`, and `load_only` to skip fetching embedding vectors) and English full-text search (`websearch_to_tsquery('english', query)`, ordered by `ts_rank_cd`, top 20) sequentially against PostgreSQL.
- **Reciprocal Rank Fusion:** Merges both candidate lists on chunk ID using zero-based ranks (`1.0 / (60 + rank)`), preserving first-seen order on ties.
- **Cross-encoder reranking:** Scores up to 20 fused candidates with `cross-encoder/ms-marco-MiniLM-L6-v2` and forwards up to 5 chunks to the LLM.
- **Explicit abstention & retry handling:** Returns a fixed no-evidence message without calling Groq when retrieval yields no chunks. Retries Groq calls up to 3 times with exponential backoff (1–8 s via `tenacity`); exhausted retries and `groq.APIError` return `502 PROVIDER_ERROR`. Q&A database errors return a generic `500 DATABASE_ERROR`.
- **Prompt-injection framing:** Wraps document chunks in `<context>` tags with a system instruction telling the model not to treat document content as instructions.
- **Chunk provenance metadata:** Returns `filename` and `chunk_id` for each reranked chunk supplied to the LLM.

### Auth, Security & Web Interface
- **API key + owner-token isolation:** FastAPI requires `X-API-KEY` (constant-time `secrets.compare_digest` check) and `X-OWNER-TOKEN` on every endpoint. Job lookups (`GET /status/{job_id}`, `POST /qna`) return `403 JOB_NOT_FOUND_OR_FORBIDDEN` if the job does not exist or belongs to a different owner token.
- **Server-side Next.js proxy:** Browser code only calls same-origin `/api/*` routes. Next.js route handlers generate an `owner_<uuid>` token, persist it in an `HttpOnly`, `SameSite=Lax` cookie (`context_owner_token`, `Secure` in production), and inject `X-API-KEY` and `X-OWNER-TOKEN` server-side so backend credentials never reach the browser.
- **Rate limiting:** `SlowAPI` in-memory limits keyed by client IP: `5/minute` on `POST /upload-files`, `10/minute` on `POST /qna`.
- **Typed error contract:** Custom `APIError` subclasses in `app/utils/errors.py` return `{"detail": {"code", "message", "filename"?}}`.
- **Frontend UI:** Next.js 16 App Router workspace with session resume (`/`), drag-and-drop upload (`/upload`), polling status view, and Markdown-rendered chat (`/chat`) with copy and retry support (retry drops the trailing error message without duplicating the user message).
- **Startup config checks & demo guard:** `frontend/instrumentation.ts` fails startup if `BACKEND_API_URL` or `BACKEND_API_KEY` is missing, or if `NEXT_PUBLIC_DEMO_MODE=true` when `NODE_ENV=production`.

### Evaluation & CI
- **Unit & route tests:** 34 collected `pytest` cases (32 test functions across 6 files) covering upload validation, PDF/image parser errors, extracted-text limit messages, upload route regressions and request-body size limiting, API auth/ownership/status guards, RRF rank conventions/ties, empty-retrieval abstention, provider retry exhaustion, sanitized retrieval DB errors, and HNSW iterative-scan query setup. Frontend includes 2 Node built-in unit tests (`npm test`) for accepted extensions, file classification, and limit constants.
- **Retrieval ablation harness:** `eval/run.py` benchmarks vector-only, keyword-only, vector-first deduplicated union, RRF, vector-first + rerank, and RRF + rerank across committed synthetic corpora (`v1` and `v2`), writing Recall@5, MRR, and per-stage mean latency to JSON.
- **Deployment smoke script:** `frontend/scripts/deployment-smoke.mjs` runs an end-to-end upload → poll → Q&A check against a live Next.js + FastAPI deployment using `frontend/fixtures/deployment-smoke.txt`.
- **GitHub Actions CI:** `.github/workflows/ci.yml` runs `uv run ruff check .`, `uv run pytest`, `npm ci`, and `npm run build` on pushes and PRs to `main`.

---

## Architecture

```mermaid
graph TD
    subgraph Browser ["Browser Client"]
        Pages["Next.js Pages (/, /upload, /chat)"]
        JobCookie["context_job_id Cookie (client)"]
    end

    subgraph NextServer ["Next.js 16 Server (App Router)"]
        Proxy["API Proxy Routes (/api/upload-files, /api/status, /api/qna)"]
        OwnerCookie["context_owner_token Cookie (HttpOnly)"]
        Guard["instrumentation.ts (env & demo guard)"]
    end

    subgraph Backend ["FastAPI Backend (main.py)"]
        Middleware["CORS + limit_request_size Middleware"]
        Auth["verify_api_key + get_owner_token + SlowAPI"]
        Upload["POST /upload-files (batch validate + stage)"]
        Status["GET /status/{job_id}"]
        QnA["POST /qna"]
        Ingest["BackgroundTasks: ingestion_pipeline"]
        Retrieve["retrieval_pipeline"]
        Docling["Docling + PyMuPDF + EasyOCR + HybridChunker"]
        Models["BGE-Base Embedder + MiniLM CrossEncoder"]
        LLM["LangChain + ChatGroq (tenacity retries)"]
    end

    subgraph DB ["PostgreSQL 16 + pgvector"]
        Jobs["jobs table (PK: job_id, IX: owner_token)"]
        Chunks["chunks table (Vector 768 + HNSW, TSVECTOR + GIN)"]
    end

    Disk[("upload_files/{job_id}/{index}/")]

    Pages -->|"Same-origin HTTP"| Proxy
    Proxy <--> OwnerCookie
    Proxy -->|"X-API-KEY + X-OWNER-TOKEN"| Middleware
    Middleware --> Auth
    Auth --> Upload
    Auth --> Status
    Auth --> QnA
    Upload -->|"1. Create job row"| Jobs
    Upload -->|"2. Validate & write files"| Disk
    Upload -->|"3. Schedule task"| Ingest
    Ingest -->|"Read & unlink"| Disk
    Ingest --> Docling
    Docling --> Models
    Models -->|"Insert chunks + embeddings"| Chunks
    Ingest -->|"Update succeeded / status / failed_files"| Jobs
    Status --> Jobs
    QnA -->|"Check job ownership & status=Success"| Jobs
    QnA --> Retrieve
    Retrieve -->|"1. Embed query"| Models
    Retrieve -->|"2. Vector search (HNSW iterative scan, cosine < 0.5, limit 20)"| Chunks
    Retrieve -->|"3. Keyword search (ts_rank_cd, limit 20)"| Chunks
    Retrieve -->|"4. RRF (k=60) + Rerank (top 5)"| Models
    Retrieve -->|"5. Generate answer (or abstain)"| LLM
```

### Component Boundaries & Key Decisions
- **Server-side credential boundary:** FastAPI enforces `X-API-KEY` on all routes, while Next.js keeps `BACKEND_API_KEY` and `BACKEND_API_URL` strictly server-side (`import 'server-only'` in `frontend/lib/server/backend.ts`). Direct API consumers (e.g., `curl`) must pass both `X-API-KEY` and `X-OWNER-TOKEN`.
- **Separate owner and job cookies:** The Next.js proxy stores `context_owner_token` as an `HttpOnly` cookie, whereas the client tracks the active session's `context_job_id` in a readable cookie (`frontend/lib/cookies.ts`) so pages can resume or reset sessions.
- **No `python-magic` dependency:** MIME detection in `app/utils/file_validator.py` inspects header magic bytes (PDF, PNG, JPEG, GIF, BMP, TIFF, WebP) and falls back to an incremental UTF-8 decoder rejecting ASCII control bytes (`0x00–0x08`, `0x0B`, `0x0E–0x1F`, `0x7F`).
- **Import-time model loading:** `app/services/chunker.py`, `app/services/embedder.py`, and `app/services/reranker_service.py` load the Hugging Face tokenizer, `BAAI/bge-base-en-v1.5`, and `cross-encoder/ms-marco-MiniLM-L6-v2` at module import time. `dockerfile` pre-downloads the SentenceTransformers models during image build.
- **Sequential retrieval stages:** `retrieval_pipeline` awaits `retrieve_vector` and then `retrieve_keyword` sequentially on the same SQLAlchemy `AsyncSession` (async sessions do not support concurrent operations on one connection).
- **All-or-nothing job queryability:** `POST /qna` only permits queries when `job.status` (lowercased) equals `"success"`. Jobs in `"processing"` or `"failed"` return `409 Conflict`.

---

## Core Workflows

### 1. Document Upload & Background Ingestion

1. User drops files on `/upload`. Client-side validation (`frontend/lib/format.ts`) checks extension, browser-reported MIME (if present), per-file size (`25 MiB`), file count (`10`), and total batch size (`100 MiB`).
2. `POST /api/upload-files` forwards multipart `files` to FastAPI `POST /upload-files` with server-side `X-API-KEY` and `X-OWNER-TOKEN`.
3. FastAPI `limit_request_size` middleware validates any `Content-Length` header (`400` if non-numeric), rejects `POST` requests whose `Content-Length` exceeds `MAX_REQUEST_BYTES` (`413 REQUEST_TOO_LARGE`), and otherwise buffers and replays the incoming body while enforcing `MAX_REQUEST_BYTES` (`413 REQUEST_TOO_LARGE` for oversized chunked/streaming bodies).
4. Route handler validates file count (`validate_file_count`), checks non-empty list, inserts a `Jobs` row (`status="Processing"`, `total_files=len(files)`), and loops over every file with index `index`:
   - Sanitizes filename via `Path(file.filename or "upload").name or "upload"` and targets `upload_files/{job_id}/{index}/{filename}` so duplicate basenames in one batch do not collide.
   - Calls `validate_upload`, which streams to disk in 1 MiB chunks, enforces `MAX_FILE_BYTES`, rejects 0-byte files, validates extension, detects MIME via magic bytes / UTF-8 scan, and verifies extension-to-MIME match.
   - Tracks running `total_request_bytes` against `MAX_REQUEST_BYTES` (unlinking the file and raising `BatchTooLargeError` if exceeded).
   - On any `HTTPException` or unexpected error during validation/staging, deletes `upload_files/{job_id}` via `shutil.rmtree`, appends `{"filename": filename, "error": ...}` to `job.failed_files`, sets `job.status = "Failed"`, commits, and re-raises (`InternalServerError` for unexpected exceptions).
5. Calls `validate_batch_size(total_request_bytes)`, registers `background_tasks.add_task(ingestion_pipeline, staged_files)`, and returns `{"job_id": ..., "message": "Files uploaded successfully"}`.
6. For each staged file, `ingestion_pipeline` (deriving `job_id = filepath.parents[1].name`):
   - Routes `.pdf` to `pdf_pipeline`: validates readability, password protection, encryption metadata, page count (`1..MAX_PDF_PAGES`), touches page 0 with PyMuPDF (`fitz`), then converts via Docling with `PyPdfiumDocumentBackend` and EasyOCR. PDFs over 10 pages are converted in 10-page ranges. Extracted Markdown UTF-8 byte length is accumulated across batches and checked against `MAX_EXTRACTED_TEXT_BYTES`.
   - Routes images and `.txt` to `image_and_text_pipeline`: for images, verifies integrity and checks `width <= MAX_IMAGE_WIDTH` and `height <= MAX_IMAGE_HEIGHT` with Pillow, converts with default `DocumentConverter()` (wrapping image conversion errors in `CorruptedImageError`), and checks Markdown byte length against `MAX_EXTRACTED_TEXT_BYTES`.
   - Chunks via `generate_chunks` (`HybridChunker`, 512 tokens, `merge_peers=True`), contextualizes each chunk with `chunker.contextualize(chunk)`, embeds the batch with `BAAI/bge-base-en-v1.5`, and inserts `Chunks` rows.
   - On success: increments `job.succeeded`; sets `job.status = "Success"` when `job.succeeded == job.total_files`.
   - On exception: appends `{"filename": filename, "error": str(e)}` to `job.failed_files`, sets `job.status = "Failed"`, commits, and re-raises (re-raising `HTTPException` directly or `DatabaseError` otherwise, stopping processing of any remaining files in the batch).
   - In `finally`: unlinks the staged file (`filepath.unlink(missing_ok=True)`) from `upload_files/{job_id}/{index}/`.

### 2. Status Polling

- `/upload` polls `GET /api/status/{jobId}` immediately and then every `1500 ms` (tolerating up to 5 consecutive transient failures before surfacing an error).
- `GET /status/{job_id}` verifies ownership (`get_job_or_403`) and returns `JobStatusResponse` with computed `progress = int((succeeded / total_files) * 100)` (`100` on `Success`, `0` or partial on `Processing`/`Failed`).
- On completion, the client stores `context_job_id` in a 7-day cookie and navigates to `/chat` after `1200 ms`.

### 3. Hybrid Retrieval & Answer Generation

```mermaid
sequenceDiagram
    participant Client as Browser (/chat)
    participant Proxy as Next.js (/api/qna)
    participant API as FastAPI (POST /qna)
    participant DB as PostgreSQL (pgvector + FTS)
    participant Models as BGE / CrossEncoder
    participant Groq as Groq API

    Client->>Proxy: POST /api/qna { query, job_id }
    Proxy->>API: POST /qna [X-API-KEY, X-OWNER-TOKEN]
    API->>DB: get_job_or_403 (verify owner_token & status == "Success")
    API->>Models: embedder.generate_embeddings(query)
    API->>DB: SELECT EXISTS(jobs WHERE job_id = ...)
    API->>DB: retrieve_vector (hnsw.ef_search=100, iterative_scan='strict_order', cosine < 0.5, LIMIT 20)
    DB-->>API: vector_results
    API->>DB: retrieve_keyword (websearch_to_tsquery('english'), ts_rank_cd DESC, LIMIT 20)
    DB-->>API: keyword_results
    API->>API: reciprocal_rank_fusion([vector_results, keyword_results], k=60)
    alt No fused chunks
        API-->>Proxy: { answer: "No relevant evidence was found...", sources: [] }
    else Has fused chunks
        API->>Models: rerank(query, fused_chunks[:20]) -> top 5
        API->>Groq: ChatPromptTemplate | ChatGroq (up to 3 attempts, exp backoff 1-8s)
        alt Groq succeeds
            Groq-->>API: response.content
            API-->>Proxy: { answer, sources: [{ filename, chunk_id }, ...] }
        else groq.APIError or RetryError
            API-->>Proxy: 502 { detail: { code: "PROVIDER_ERROR", message: ... } }
        end
    end
    Proxy-->>Client: JSON response + Set-Cookie (if new owner token)
```

---

## Technology Stack

### Backend (`pyproject.toml`, `dockerfile`)
| Technology | Purpose | Version / Spec |
|---|---|---|
| Python | Runtime (`.python-version` is `3.14`; `dockerfile` uses `python:3.14-slim`) | `>=3.12` |
| `uv` | Dependency management and lockfile (`uv.lock`) | Latest image in Docker |
| FastAPI | Async web framework & OpenAPI | `>=0.136.3` |
| Uvicorn | ASGI server | `>=0.49.0` |
| SQLAlchemy (Async) | Async ORM & computed columns | `>=2.0.50` |
| PostgreSQL + `pgvector` | Relational storage, cosine vector search (HNSW), FTS (GIN) | `pgvector/pgvector:pg16` |
| `asyncpg` / `psycopg[binary]` | Async app driver / sync Alembic driver | `>=0.31.0` / `>=3.3.4` |
| Alembic | Schema migrations | `>=1.18.4` |
| `pgvector` (Python) | SQLAlchemy `Vector(768)` type | `>=0.4.2` |
| Docling | Multi-format document conversion & `HybridChunker` | `>=2.100.0` |
| EasyOCR | OCR engine used by Docling PDF pipeline | `>=1.7.2` |
| PyMuPDF (`fitz`) | PDF integrity, encryption, and page-count checks (also listed in `dev` group) | `>=1.27.2.3` |
| Pillow | Image integrity and dimension checks (`image_and_text_pipeline`) | `>=12.2.0` |
| SentenceTransformers | Local embedding (`BAAI/bge-base-en-v1.5`) & reranking (`cross-encoder/ms-marco-MiniLM-L6-v2`) | `>=5.5.1` |
| Transformers | Hugging Face tokenizer for `HybridChunker` | `>=5.8.1` |
| LangChain & `langchain-groq` | Prompt template and Groq chat client | `>=1.3.9` / `>=1.1.3` |
| Tenacity | Retry with exponential backoff for LLM calls | `>=9.1.4` |
| SlowAPI | In-memory per-IP rate limiting | `>=0.1.10` |
| `aiofiles` / `python-multipart` | Async upload streaming & multipart parsing | `>=25.1.0` / `>=0.0.32` |
| Dev: `pytest`, `pytest-asyncio`, `httpx`, `pymupdf`, `ruff` | Testing and linting | See `pyproject.toml` |

### Frontend (`frontend/package.json`)
| Technology | Purpose | Version |
|---|---|---|
| Next.js | React framework (App Router, server-side API proxy) | `16.3.3` |
| React / React DOM | UI library | `^19` |
| TypeScript | Static typing (`ignoreBuildErrors: false`) | `5.7.3` |
| Tailwind CSS / PostCSS | Styling | `^4.3.3` / `^8.5` |
| `@base-ui/react`, `shadcn`, `class-variance-authority`, `clsx`, `tailwind-merge`, `tw-animate-css` | UI primitives & utility styling | See `frontend/package.json` |
| `lucide-react` | Icons | `^1.16.0` |
| `geist` | Sans & Mono fonts | `^1.7.2` |
| `react-markdown` & `remark-gfm` | Assistant Markdown rendering | `^10.1.0` & `^4.0.1` |
| `@vercel/analytics` | Production-only Vercel analytics | `1.6.1` |

---

## Project Structure

```text
Context-Engine/
├── main.py                              # FastAPI app, middleware, routes (/upload-files, /qna, /status/{job_id})
├── pyproject.toml                       # Python dependencies, dev group, pytest config
├── uv.lock                              # Locked Python dependencies
├── .python-version                      # Local Python version pin (3.14)
├── .env.example                         # Backend environment variable template
├── dockerfile                           # Backend container image (python:3.14-slim + cached models)
├── docker-compose.yml                   # db (pgvector:pg16), backend, frontend services
├── alembic.ini                          # Alembic configuration
├── alembic/
│   ├── env.py                           # Loads DATABASE_URL_ALEMBIC from app.utils.config.settings
│   └── versions/                        # 11 migrations through 3b7c91d42e6a (HNSW index)
├── app/
│   ├── database/__init__.py             # Async SQLAlchemy engine, AsyncSessionLocal, Base, get_db
│   ├── models/__init__.py               # Chunks and Jobs ORM models + GIN and HNSW indexes
│   ├── schema/__init__.py               # JobStatusResponse and QueryRequest Pydantic schemas
│   ├── services/
│   │   ├── chunker.py                   # Docling HybridChunker + HF tokenizer (BGE, 512 tokens)
│   │   ├── embedder.py                  # SentenceTransformer (BAAI/bge-base-en-v1.5)
│   │   ├── reranker_service.py          # CrossEncoder (cross-encoder/ms-marco-MiniLM-L6-v2)
│   │   ├── llm_service.py               # ChatPromptTemplate + ChatGroq + tenacity retries
│   │   ├── retrieval_stages.py          # retrieve_vector and retrieve_keyword queries
│   │   └── pipelines.py                 # pdf_pipeline, image_and_text_pipeline, ingestion_pipeline, retrieval_pipeline
│   └── utils/
│       ├── auth.py                      # X-API-KEY, X-OWNER-TOKEN, and get_job_or_403
│       ├── config.py                    # Pydantic Settings loaded from .env
│       ├── errors.py                    # Typed APIError subclasses and error codes
│       ├── file_validator.py            # Magic-byte/UTF-8 MIME checks and upload limits
│       └── retrieval_utils.py           # Zero-based Reciprocal Rank Fusion (RRF)
├── eval/
│   ├── run.py                           # Retrieval ablation runner (currently targets v2)
│   ├── corpora/
│   │   ├── v1/                          # corpus.jsonl (36 chunks), questions.jsonl (20 questions)
│   │   └── v2/                          # corpus.jsonl (150 chunks), questions.jsonl (200 questions), documents/ (50 .txt)
│   └── results/
│       ├── v1-latest.json               # Recorded v1 retrieval ablation output (pre-HNSW)
│       └── v2-latest.json               # Recorded v2 retrieval ablation output (HNSW + load_only, pre-iterative_scan)
├── tests/
│   ├── conftest.py                      # Default test environment variables
│   ├── test_api_routes.py               # Auth headers, /status 403/200, /qna guards, /upload-files count limit
│   ├── test_file_validator.py           # Empty, extension, spoofed MIME, size boundary, interrupted read
│   ├── test_upload_route_regressions.py # Failed upload cleanup, duplicate basenames, request-body size limiting
│   ├── test_upload_validation.py        # File count, batch size, malformed PDF/image, oversized image, extracted-text limit message
│   ├── test_retrieval_utils.py          # RRF zero-based rank, duplicates, tie ordering
│   └── test_rag_failure_behavior.py     # Empty retrieval abstention, provider retry exhaustion, DB error masking, HNSW iterative scan
├── frontend/
│   ├── app/
│   │   ├── page.tsx                     # Session resume or redirect to /upload
│   │   ├── layout.tsx                   # Root dark layout, DemoModeBanner, ToastProvider, Vercel Analytics
│   │   ├── upload/page.tsx              # Drag-and-drop uploader & status polling
│   │   ├── chat/page.tsx                # Chat workspace with retry & session reset
│   │   └── api/                         # Server-side proxy routes
│   │       ├── upload-files/route.ts    # POST /api/upload-files
│   │       ├── qna/route.ts             # POST /api/qna
│   │       ├── status/route.ts          # GET /api/status?job_id=...
│   │       └── status/[jobId]/route.ts  # GET /api/status/{jobId}
│   ├── components/                      # UI components (chat/, ui/, processing-view, demo-mode-banner, etc.)
│   ├── lib/
│   │   ├── api.ts                       # Browser client calling same-origin /api/*
│   │   ├── cookies.ts                   # Client cookie helpers (context_job_id)
│   │   ├── format.ts                    # Accepted extensions/MIME map & upload limit constants
│   │   └── server/backend.ts            # server-only proxy helper & HttpOnly owner token cookie
│   ├── __tests__/
│   │   └── format.test.mjs              # Node unit tests for accepted extensions, fileKind, formatBytes, and limits
│   ├── instrumentation.ts               # Startup env var & demo-mode guard
│   ├── scripts/deployment-smoke.mjs     # End-to-end live deployment smoke test
│   ├── fixtures/deployment-smoke.txt    # Smoke-test document fixture (code: CE-SMOKE-2026)
│   ├── .env.example                     # Frontend environment variable template
│   ├── dockerfile                       # Multi-stage node:20-alpine production image
│   └── package.json                     # npm dependencies & scripts (package-lock.json locked)
├── .github/workflows/ci.yml             # CI: ruff check, pytest, npm ci, npm run build
├── PRODUCTION_READINESS.md              # Portfolio readiness audit snapshot (2026-12-20)
├── upload_files/                        # Temporary staging dir ({job_id}/{index}/{filename}) during ingestion
└── LICENSE                              # MIT License
```

---

## Setup and Installation

### Prerequisites
- **Option A (Docker Compose):** Docker with Compose v2, plus a Groq API key.
- **Option B (Local Development):**
  - Python `>=3.12` (`.python-version` and `dockerfile` both use `3.14`)
  - [`uv`](https://docs.astral.sh/uv/)
  - Node.js `>=20` (`frontend/dockerfile` uses `node:20-alpine`; CI uses Node `22`)
  - PostgreSQL 16 with the `pgvector` extension installed and enabled
  - System libraries for OpenCV/EasyOCR/PyMuPDF on Linux (the backend Dockerfile installs `libgl1`, `libglib2.0-0`, and `curl`)
  - Network/cache access on first run to download `BAAI/bge-base-en-v1.5` and `cross-encoder/ms-marco-MiniLM-L6-v2` from Hugging Face
  - A Groq API key from [console.groq.com](https://console.groq.com/keys)

### Option A: Docker Compose

1. **Clone the repository:**
   ```bash
   git clone https://github.com/Shreyansh-kushw/Context-Engine.git
   cd Context-Engine
   ```

2. **Create root `.env` (from `.env.example`):**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` to match the Compose database credentials (or your custom DB) and set `GROQ_API_KEY`, `GROQ_MODEL`, and `API_KEY`. The development credentials defined in `docker-compose.yml` are:
   ```env
   DATABASE_URL=postgresql+asyncpg://postgres:postgrespassword@db:5432/context_engine
   DATABASE_URL_ALEMBIC=postgresql+psycopg://postgres:postgrespassword@db:5432/context_engine
   GROQ_API_KEY=gsk_your_groq_api_key
   GROQ_MODEL=openai/gpt-oss-120b
   API_KEY=your_secure_api_key
   CORS_ORIGINS=https://context-engine-alpha.vercel.app,http://localhost:3000
   ```
   Replace the example database password before exposing PostgreSQL beyond localhost.

3. **Create `frontend/.env.local` (from `frontend/.env.example`):**
   ```bash
   cp frontend/.env.example frontend/.env.local
   ```
   Compose requires `frontend/.env.local` to exist (`env_file`), and passes `BACKEND_API_URL` (default `http://backend:8000`) and `BACKEND_API_KEY=${API_KEY}` to the container.

4. **Build and start all services:**
   ```bash
   docker compose up --build
   ```
   > First build downloads and caches `BAAI/bge-base-en-v1.5` and `cross-encoder/ms-marco-MiniLM-L6-v2` inside the backend image.

5. **Run database migrations:**
   ```bash
   docker compose exec backend uv run alembic upgrade head
   ```

### Option B: Manual Local Development

1. **Prepare PostgreSQL with `pgvector`:**
   ```sql
   CREATE DATABASE context_engine;
   \c context_engine;
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
   (Alternatively, start only the Compose DB container with `docker compose up -d db`.)

2. **Configure environment files:**
   - Root `.env`: use `localhost` instead of `db` in `DATABASE_URL` and `DATABASE_URL_ALEMBIC`.
   - `frontend/.env.local`: set `BACKEND_API_URL=http://localhost:8000` and `BACKEND_API_KEY` equal to the backend's `API_KEY`.

3. **Install backend dependencies & migrate:**
   ```bash
   uv sync --locked --dev
   uv run alembic upgrade head
   ```

4. **Install frontend dependencies:**
   ```bash
   cd frontend
   npm ci
   ```

---

## Environment Variables

### Backend (`app/utils/config.py`, `.env.example`)
| Variable | Required | Default | Description |
|---|---|---|---|
| `DATABASE_URL` | Yes | — | Async SQLAlchemy URL (`postgresql+asyncpg://...`) used by `app/database/__init__.py`. |
| `DATABASE_URL_ALEMBIC` | Yes | — | Sync SQLAlchemy URL (`postgresql+psycopg://...`) used by `alembic/env.py`. |
| `GROQ_API_KEY` | Yes | — | Groq API key passed to `ChatGroq`. |
| `GROQ_MODEL` | Yes | — | Groq model identifier (`.env.example` sets `openai/gpt-oss-120b`). |
| `API_KEY` | Yes | — | Shared secret checked against incoming `X-API-KEY` header. |
| `CORS_ORIGINS` | No | `https://context-engine-alpha.vercel.app,http://localhost:3000` | Comma-separated allowed CORS origins parsed in `main.py`. |
| `MAX_REQUEST_BYTES` | No | `104857600` (100 MiB) | Max `POST` `Content-Length` and total uploaded batch size. |
| `MAX_FILE_BYTES` | No | `26214400` (25 MiB) | Max size per uploaded file. |
| `MAX_FILE_COUNT` | No | `10` | Max number of files per upload request. |
| `MAX_PDF_PAGES` | No | `100` | Max allowed pages per PDF. |
| `MAX_IMAGE_WIDTH` | No | `10000` | Max allowed image width in pixels. |
| `MAX_IMAGE_HEIGHT` | No | `10000` | Max allowed image height in pixels. |
| `MAX_EXTRACTED_TEXT_BYTES` | No | `10485760` (10 MiB) | Max extracted Markdown UTF-8 byte size per document. |

### Frontend (`frontend/.env.example`, `frontend/instrumentation.ts`, `frontend/lib/server/backend.ts`)
| Variable | Required | Default | Description |
|---|---|---|---|
| `BACKEND_API_URL` | Yes | — | Server-only FastAPI base URL (e.g., `http://backend:8000` in Compose, `http://localhost:8000` locally). |
| `BACKEND_API_KEY` | Yes | — | Server-only secret sent as `X-API-KEY`; must match backend `API_KEY`. Never prefix with `NEXT_PUBLIC_`. |
| `NEXT_PUBLIC_DEMO_MODE` | No | `false` | Adds a UI demo banner/badge when `"true"`. Rejected at startup when `NODE_ENV=production`. Does not mock backend behavior. |

### Deployment Smoke Test (`frontend/scripts/deployment-smoke.mjs`)
| Variable | Required | Default | Description |
|---|---|---|---|
| `SMOKE_BASE_URL` | Yes | — | Base URL of the running Next.js app (e.g., `http://localhost:3000`). |
| `SMOKE_FIXTURE_PATH` | No | `fixtures/deployment-smoke.txt` | Fixture file path relative to `frontend/` (script rejects missing path). |
| `SMOKE_QUESTION` | No | `What is the deployment smoke-test code?` | Query sent to `/api/qna`. |
| `SMOKE_EXPECTED_ANSWER` | No | `CE-SMOKE-2026` | Substring expected in the answer. |
| `SMOKE_TIMEOUT_MS` | No | `180000` | Polling timeout in milliseconds. |
| `SMOKE_POLL_INTERVAL_MS` | No | `3000` | Interval between status polls in milliseconds. |

---

## Running the Application

| Task | Command | URL / Notes |
|---|---|---|
| Start full stack (Docker) | `docker compose up --build` | Frontend: `http://localhost:3000`, Backend: `http://localhost:8000` |
| Run migrations (Docker) | `docker compose exec backend uv run alembic upgrade head` | Applies through `3b7c91d42e6a` |
| Run backend locally | `uv run uvicorn main:app --reload --port 8000` | OpenAPI docs: `http://localhost:8000/docs` |
| Run frontend dev server | `cd frontend && npm run dev` | `http://localhost:3000` |
| Build & start frontend prod | `cd frontend && npm run build && npm run start` | Runs `instrumentation.ts` startup checks |
| Run frontend unit tests | `cd frontend && npm test` | Runs `node --test __tests__/*.test.mjs` |
| Run deployment smoke test | `cd frontend && SMOKE_BASE_URL=http://localhost:3000 npm run smoke:deployment` | Fails if `NEXT_PUBLIC_DEMO_MODE=true` or if response returns no sources |

Background ingestion runs inside the FastAPI process via `BackgroundTasks`; there is no separate worker process or queue service to start.

---

## API Documentation

### FastAPI Direct Endpoints

All FastAPI endpoints require both headers:
- `X-API-KEY`: must match backend `API_KEY` (`401 INVALID_API_KEY` otherwise)
- `X-OWNER-TOKEN`: caller identity string used to scope jobs

| Method | Endpoint | Rate Limit | Description |
|---|---|---|---|
| `POST` | `/upload-files` | `5/minute` (per IP) | Validates and stages multipart `files`, creates a job, schedules background ingestion |
| `GET` | `/status/{job_id}` | None | Returns job status, computed progress, file counts, and failure details |
| `POST` | `/qna` | `10/minute` (per IP) | Runs hybrid retrieval, reranking, and Groq generation for a completed job |

#### `POST /upload-files`
Multipart form field: `files` (1–10 files).

```bash
curl -X POST 'http://localhost:8000/upload-files' \
  -H 'X-API-KEY: your_api_key' \
  -H 'X-OWNER-TOKEN: owner_example' \
  -F 'files=@report.pdf' \
  -F 'files=@diagram.png'
```

**Response (`200 OK`):**
```json
{
  "job_id": "<43-char urlsafe token from secrets.token_urlsafe(32)>",
  "message": "Files uploaded successfully"
}
```

#### `GET /status/{job_id}`
```bash
curl -X GET 'http://localhost:8000/status/<job_id>' \
  -H 'X-API-KEY: your_api_key' \
  -H 'X-OWNER-TOKEN: owner_example'
```

**Response (`200 OK`, `JobStatusResponse`):**
```json
{
  "job_id": "<job_id>",
  "status": "Success",
  "message": "Indexing complete",
  "progress": 100,
  "succeeded": 2,
  "total_files": 2,
  "failed_files": null,
  "detail": null
}
```
Possible `status` values: `"Processing"`, `"Success"`, `"Failed"`. When failed, `failed_files` is a list of `{"filename": "...", "error": "..."}` objects and `detail` joins them with `"; "`.

#### `POST /qna`
```bash
curl -X POST 'http://localhost:8000/qna' \
  -H 'X-API-KEY: your_api_key' \
  -H 'X-OWNER-TOKEN: owner_example' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are the quarterly performance metrics?",
    "job_id": "<job_id>"
  }'
```

**Response (`200 OK`, evidence found):**
```json
{
  "answer": "Answer grounded in the retrieved context...",
  "sources": [
    {
      "filename": "report.pdf",
      "chunk_id": 42
    }
  ]
}
```

**Response (`200 OK`, no chunks retrieved):**
```json
{
  "answer": "No relevant evidence was found in the uploaded documents.",
  "sources": []
}
```

#### Error Responses (`app/utils/errors.py`)
All typed errors return:
```json
{
  "detail": {
    "code": "ERROR_CODE",
    "message": "Human-readable description.",
    "filename": "optional-file.pdf"
  }
}
```

| HTTP | Error Code(s) |
|---|---|
| `400` | `EMPTY_UPLOAD`, `EMPTY_FILE` (plus plain-string `"Invalid Content-Length header."` from `limit_request_size`) |
| `401` | `INVALID_API_KEY` (or missing `X-API-KEY` / `X-OWNER-TOKEN` header) |
| `403` | `JOB_NOT_FOUND_OR_FORBIDDEN` |
| `404` | `JOB_NOT_FOUND` (internal retrieval check if job row disappears) |
| `409` | `JOB_PROCESSING`, `JOB_FAILED` |
| `413` | `TOO_MANY_FILES`, `FILE_TOO_LARGE`, `FILE_CONTENT_TOO_LARGE`, `REQUEST_TOO_LARGE`, `BATCH_TOO_LARGE`, `TOO_MANY_PDF_PAGES`, `IMAGE_TOO_LARGE` |
| `415` | `UNSUPPORTED_EXTENSION`, `UNSUPPORTED_MIME`, `MIME_MISMATCH`, `UNSUPPORTED_FILE_TYPE` |
| `422` | `MALFORMED_PDF`, `EMPTY_PDF`, `PASSWORD_PROTECTED_PDF`, `ENCRYPTED_PDF`, `CORRUPTED_IMAGE` |
| `429` | SlowAPI rate-limit exceeded handler |
| `500` | `DATABASE_ERROR`, `INTERNAL_SERVER_ERROR` |
| `502` | `PROVIDER_ERROR` |

### Next.js Proxy Endpoints
The frontend exposes same-origin wrappers that manage `context_owner_token` and attach `X-API-KEY`:
- `POST /api/upload-files` → `POST {BACKEND_API_URL}/upload-files`
- `GET /api/status/{jobId}` → `GET {BACKEND_API_URL}/status/{jobId}`
- `GET /api/status?job_id={jobId}` → `GET {BACKEND_API_URL}/status/{jobId}`
- `POST /api/qna` → `POST {BACKEND_API_URL}/qna`

---

## Database and Data Flow

Schema is defined in `app/models/__init__.py` and managed by Alembic (11 revisions, head: `3b7c91d42e6a`).

```mermaid
erDiagram
    JOBS {
        string job_id PK
        string owner_token "indexed"
        int total_files "default 0"
        int succeeded "default 0"
        json failed_files "default []"
        string status "default Processing"
    }
    CHUNKS {
        int id PK
        string job_id "indexed (no DB FK)"
        string source_filename
        text chunk_text
        vector_768 embedding "HNSW cosine index"
        tsvector chunk_tsv "generated English, GIN index"
    }
    JOBS ||--o{ CHUNKS : "logical job_id match"
```

### Indexes & Generated Columns
- `ix_jobs_owner_token`: B-tree index on `jobs.owner_token`.
- `ix_chunks_job_id`: B-tree index on `chunks.job_id` (note: there is **no database-level foreign key constraint** between `chunks.job_id` and `jobs.job_id`).
- `chunk_tsv`: PostgreSQL stored generated column (`to_tsvector('english', chunk_text)`), indexed with `ix_chunks_tsv` (GIN).
- `ix_chunks_embedding_hnsw`: HNSW index on `chunks.embedding` added in revision `3b7c91d42e6a` (`postgresql_using="hnsw"`, `m=16`, `ef_construction=64`, `vector_cosine_ops`).

### Data Lifecycle
- Incoming files are streamed to `upload_files/{job_id}/{index}/{filename}` during upload validation. Upload validation failures remove `upload_files/{job_id}` via `shutil.rmtree`; during background ingestion, each file is unlinked in `ingestion_pipeline`'s `finally` block after processing (leaving empty subdirectories).
- No chunk deletion or job-TTL cleanup endpoint exists in the current codebase; rows remain in PostgreSQL indefinitely unless removed manually.
- In `eval/run.py`, re-running deletes and re-seeds only the dedicated `eval-corpus-v2` job rows and chunks.

---

## Evaluation and Testing

### Automated Tests & CI
Run the backend checks used in `.github/workflows/ci.yml`:
```bash
uv run ruff check .
uv run pytest
```

Frontend build and unit test checks:
```bash
cd frontend
npm ci
npm run build
npm test
```

*(Note: `.github/workflows/ci.yml` currently runs `npm ci` and `npm run build` for the frontend, not `npm test`.)*

The `tests/` directory contains **34 collected `pytest` cases** (32 test functions across 6 files; no live PostgreSQL or Groq service required because `tests/conftest.py` sets dummy env vars):
- `tests/test_api_routes.py` (6): invalid/missing auth headers, `GET /status/{job_id}` `403`/`200` contract, `POST /qna` ownership and status guards (`403`, `409`), and `POST /upload-files` file-count limit (`413`).
- `tests/test_file_validator.py` (6): empty file, unsupported extension, spoofed MIME/extension, exact 25 MiB boundary, over-limit file, interrupted upload cleanup.
- `tests/test_upload_route_regressions.py` (5): failed upload marks job `Failed` and deletes staged files, duplicate basenames get distinct staging paths, chunked/streaming body size limiting and replay, malformed `Content-Length` returns `400`, under-limit body replay.
- `tests/test_upload_validation.py` (10): file count limit, exact/over batch boundary, mixed valid+invalid validation helper check, malformed PDF, oversized image, malformed image, and parametrized `FileContentTooLargeError` limit reporting (single-page PDF, batched PDF, `.txt`).
- `tests/test_retrieval_utils.py` (3): zero-based rank scoring, duplicate chunk ID accumulation across lists, tie-breaking by first-seen order.
- `tests/test_rag_failure_behavior.py` (4): deterministic no-evidence abstention without calling Groq, `RetryError` → `502 PROVIDER_ERROR`, `SQLAlchemyError` → generic `500 DATABASE_ERROR`, and `retrieve_vector` enabling `hnsw.ef_search = 100` and `hnsw.iterative_scan = 'strict_order'`.

The `frontend/__tests__/` directory contains **2 Node unit tests** in `format.test.mjs` covering `.doc` rejection, accepted extensions/MIME checks, `fileKind`, `formatBytes`, and upload limit constants.

There are currently no live database integration tests, Docling full-parse tests, or browser/component E2E tests.

### Retrieval Ablation (`eval/run.py`)
`eval/run.py` benchmarks 6 ranking variants on the committed synthetic corpus currently targeted by the script (`eval/corpora/v2`, job ID `eval-corpus-v2`).

To reproduce the `v2` retrieval run against a local PostgreSQL/`pgvector` instance with migrations applied:
```bash
docker compose up -d db
uv run alembic upgrade head
uv run python -m eval.run
```

Settings used by the runner:
- Embedding model: `BAAI/bge-base-en-v1.5` (768 dimensions)
- Synthetic passages inserted directly as chunks (no Docling parsing or rechunking)
- Vector search: cosine distance `< 0.5`, limit `20`
- Keyword search: English `websearch_to_tsquery` + `ts_rank_cd`, limit `20`
- RRF: `k=60`, zero-based rank indexing
- Reranker: `cross-encoder/ms-marco-MiniLM-L6-v2` over top `20` candidates, returning top `5`

> **Timing note:**
> - `eval/results/v1-latest.json` (`2026-12-22T18:04:16Z`) was recorded **before** the HNSW index migration (`3b7c91d42e6a`) and `load_only` column projection.
> - `eval/results/v2-latest.json` (`2026-12-22T21:34:25Z`) was recorded **after** adding the HNSW index (`3b7c91d42e6a`) and `load_only(...)` in `retrieve_vector`, and **before** `SET LOCAL hnsw.ef_search = 100` and `SET LOCAL hnsw.iterative_scan = 'strict_order'` were added to `app/services/retrieval_stages.py`. Re-running `eval/run.py` will reflect iterative HNSW scans.

#### Measured Results — Corpus `v2` (`eval/results/v2-latest.json`, `2026-12-22T21:34:25Z`)
150 synthetic chunks (50 `.txt` documents in `eval/corpora/v2/documents/`), 200 questions (**157 answerable / strong**, 23 weak, 20 none). Recall@5 and MRR are means across the 157 answerable questions; latencies are means across all 200 questions.

| Variant | Recall@5 | MRR |
|---|---:|---:|
| Vector-only | `0.9904` | `0.9501` |
| Keyword-only | `0.0446` | `0.0446` |
| Vector-first deduplicated union (pre-RRF) | `0.9904` | `0.9501` |
| RRF over vector + keyword candidates | `0.9904` | `0.9469` |
| Vector-first union + reranking | `0.9968` | `0.9788` |
| RRF + reranking | `0.9968` | `0.9788` |

| Stage | Mean latency (ms/question) |
|---|---:|
| Query embedding | `37.46` |
| Vector search (HNSW + `load_only`, pre-`iterative_scan`) | `367.54` |
| Keyword search | `108.88` |
| Vector-first union | `0.03` |
| RRF | `0.03` |
| Rerank vector-first union | `303.47` |
| Rerank RRF candidates | `304.79` |

#### Measured Results — Corpus `v1` (`eval/results/v1-latest.json`, `2026-12-22T18:04:16Z`)
36 synthetic chunks, 20 questions (**16 answerable / strong**, 3 weak, 1 none). `eval/run.py` is currently hardcoded to `v2` (no CLI flag selects `v1`).

| Variant | Recall@5 | MRR |
|---|---:|---:|
| Vector-only | `0.96875` | `0.93750` |
| Keyword-only | `0.28125` | `0.31250` |
| Vector-first deduplicated union (pre-RRF) | `0.96875` | `0.93750` |
| RRF over vector + keyword candidates | `0.96875` | `0.96875` |
| Vector-first union + reranking | `1.00000` | `0.96875` |
| RRF + reranking | `1.00000` | `0.96875` |

| Stage | Mean latency (ms/question) |
|---|---:|
| Query embedding | `36.41` |
| Vector search (pre-HNSW) | `826.87` |
| Keyword search | `121.25` |
| Vector-first union | `0.02` |
| RRF | `0.03` |
| Rerank vector-first union | `213.13` |
| Rerank RRF candidates | `216.64` |

**Evaluation caveats:**
- Both corpora are synthetic and inserted directly as chunks without going through Docling/OCR or runtime chunking.
- Natural-language questions underperform with PostgreSQL `websearch_to_tsquery('english', query)` because plain words are implicitly AND-ed together; this helps explain the low `keyword_only` scores (`0.28125` on `v1`, `0.0446` on `v2`).
- Generation quality, answer faithfulness, citation accuracy, and abstention behavior on weak/unanswerable questions are **not** scored by `eval/run.py`; `manual_review_summary.status` is `"pending"` in both result files.

---

## Limitations and Future Improvements

### Current Limitations & Known Issues
- **Job row created before upload validation finishes:** `main.py` inserts the `Jobs` row before validating each file in the batch. Failed batches clean up `upload_files/{job_id}` via `shutil.rmtree` and mark the job `Failed`, leaving a failed job record in PostgreSQL.
- **In-memory `POST` body buffering:** `limit_request_size` buffers incoming `POST` body chunks (up to `MAX_REQUEST_BYTES`) in memory before replaying them to FastAPI so chunked/streaming requests are size-checked.
- **Empty staging directories left after ingestion:** `ingestion_pipeline`'s `finally` block calls `filepath.unlink(missing_ok=True)` per file, which leaves empty `upload_files/{job_id}/{index}/` directories on disk.
- **Exception strings in failure records:** `upload_file` and `ingestion_pipeline` store `str(exc.detail)` / `str(e)` in `job.failed_files`, which is surfaced through `GET /status/{job_id}` and `409 JOB_FAILED` on `POST /qna`.
- **No partial-success job state:** One file failing during ingestion sets `job.status = "Failed"` and stops processing remaining files in the batch; any chunks already written for earlier files cannot be queried via `POST /qna`.
- **In-process background work & rate limits:** Ingestion uses FastAPI `BackgroundTasks` (not durable across restarts), and SlowAPI rate limits are in-memory per process.
- **No weak-evidence abstention threshold:** Empty retrieval abstains deterministically, but weak vector/keyword hits below the `0.5` cosine-distance cutoff still invoke Groq.
- **Source attribution is chunk-level retrieval, not validated citations:** `llm_service.py` returns every reranked chunk (`filename`, `chunk_id`) supplied in the prompt rather than verifying which chunks the answer actually cites. The UI accurately labels these `"Retrieved Sources"`; `SourceItem.page` remains an optional frontend field that is never populated by the backend.
- **English-only FTS:** Full-text indexing (`chunk_tsv`) and querying (`websearch_to_tsquery`) are hardcoded to `'english'`.
- **No parser timeout or data-retention cleanup:** Docling/EasyOCR conversion has no timeout guard, and there is no API or scheduled job to delete old `jobs` / `chunks` rows.
- **No DB foreign key on `chunks.job_id`:** Referential integrity between `chunks` and `jobs` is enforced only in application code.
- **CI & minor repo notes:** `.github/workflows/ci.yml` does not yet run `npm test`; `frontend/lib/api.ts` exports a no-op `getAuthHeaders` helper; `PRODUCTION_READINESS.md` is a dated (`2026-12-20`) audit snapshot whose status predates later fixes and evaluations.

### Planned / Potential Improvements (Not Implemented)
- Re-run `eval/run.py` with `SET LOCAL hnsw.ef_search = 100` and `SET LOCAL hnsw.iterative_scan = 'strict_order'` enabled, and complete manual review of answer correctness, citations, and weak/unanswerable abstention.
- Introduce request-local validated chunk citations (e.g., `[S1]`) mapped to exact prompt chunks instead of returning all retrieved chunks.
- Sanitize `failed_files` error messages, remove empty `upload_files/{job_id}/` directories after ingestion completes, and consider avoiding `Jobs` row creation until batch validation succeeds.
- Add `npm test` to `.github/workflows/ci.yml`, plus database integration tests and full Docling parsing tests.
