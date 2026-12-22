# Context Engine 🔍

> A document Q&A prototype with hybrid retrieval, reciprocal rank fusion, cross-encoder reranking, and a Next.js chat interface.

[![LIVE DEMO](https://img.shields.io/badge/LIVE_DEMO-Visit_Now-blue?style=for-the-badge)](https://context-engine-alpha.vercel.app/)
[![GitHub Repository](https://img.shields.io/badge/GitHub-Repository-black?style=for-the-badge&logo=github)](https://github.com/Shreyansh-kushw/Context-Engine)
    
![Python](https://img.shields.io/badge/Language-Python_|_TypeScript-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Frontend-Next.js-black?style=flat-square&logo=next.js)
![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL_16-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![pgvector](https://img.shields.io/badge/Vector_Search-pgvector-6C63FF?style=flat-square)
![Docker](https://img.shields.io/badge/Container-Docker_Compose-2496ED?style=flat-square&logo=docker&logoColor=white)
![Groq](https://img.shields.io/badge/LLM-Groq_(Llama--3.3)-F55036?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)

**Context Engine** is a full-stack Retrieval-Augmented Generation (RAG) prototype. It combines dense vector search (`BAAI/bge-base-en-v1.5` via pgvector) with PostgreSQL full-text search, merges candidates with Reciprocal Rank Fusion (RRF), and reranks passages with `cross-encoder/ms-marco-MiniLM-L6-v2` before sending context to Groq. Answers can be incorrect or unsupported despite the retrieved context; this project does not claim to prevent hallucinations. The returned filenames identify retrieved chunks, not validated, claim-level citations.

---

## 🚀 Key Features

- **Hybrid Search (Dense + Sparse):** Combines semantic vector similarity search (`pgvector` cosine distance) with PostgreSQL full-text keyword search (`TSVECTOR` with GIN indexing and `ts_rank_cd`).
- **Reciprocal Rank Fusion (RRF):** Combines ranking positions from vector and keyword retrieval before reranking.
- **Cross-Encoder Reranking:** Scores query-passage pairs with `cross-encoder/ms-marco-MiniLM-L6-v2` and sends the selected passages to the LLM. Retrieval quality has not been measured against a labelled evaluation set.
- **Multi-Document Ingestion & Background Processing:** Asynchronous background file processing with real-time job status tracking (`/status/{job_id}`).
- **OCR & Multi-Format Document Parsing:** Ingests PDFs (with automatic 10-page batching), plain text, and images (JPG, PNG, GIF, BMP, WEBP, TIFF) using Docling and EasyOCR.
- **Hybrid Semantic Chunking:** Tokenizer-aware document splitting that preserves document headings, paragraphs, and contextual hierarchy.
- **Retrieved Sources:** Responses include filenames for retrieved chunks. These filenames do not establish which claims are supported by each source.
- **Per-Job Session Isolation:**
  - **Owner Token Auth:** Auto-generated client tokens (`X-OWNER-TOKEN`) persisted in cookies to isolate user document sessions.
  - **API Key Guard:** `X-API-KEY` header authentication with rate limiting (`SlowAPI`), a 25 MiB per-file limit, and a 100 MiB request limit.
- **Docker Compose:** Runs PostgreSQL with pgvector, the FastAPI backend, and the Next.js frontend. Setup requires environment files and a database migration step.

---

## 🛠️ Tech Stack

### Backend
| Technology | Description | Version |
|---|---|---|
| **FastAPI** | Async Python web framework | `>=0.136.3` |
| **PostgreSQL & asyncpg** | Async relational database with native vector & text search | `16` / `>=0.31.0` |
| **pgvector** | Vector similarity search extension for PostgreSQL | `>=0.4.2` |
| **SQLAlchemy 2.0 (Async)** | Async ORM with typed declarative models and computed columns | `>=2.0.50` |
| **SentenceTransformers** | Local 768-dim embeddings (`BAAI/bge-base-en-v1.5`) | `>=5.5.1` |
| **CrossEncoder** | Neural passage reranking (`cross-encoder/ms-marco-MiniLM-L6-v2`) | `>=5.5.1` |
| **Docling & EasyOCR** | Multi-format document parser, structure chunker, and OCR | `>=2.100.0` / `>=1.7.2` |
| **LangChain & Groq** | LLM orchestration and hosted generation | `>=1.3.9` / `>=1.1.3` |
| **SlowAPI** | Redis/in-memory rate limiting middleware | `>=0.1.10` |
| **Alembic** | Database migrations management | `>=1.18.4` |

### Frontend
| Technology | Description | Version |
|---|---|---|
| **Next.js** | React framework (App Router, Turbopack) | `^16.3.3` |
| **React** | UI Library | `^19.0.0` |
| **Tailwind CSS** | Styling & UI tokens | `^4.3.3` |
| **Lucide React** | Icons | `^1.16.0` |
| **React Markdown & Remark GFM** | AI response markdown rendering | `^10.1.0` & `^4.0.1` |

---

## 🏗️ System Architecture

```mermaid
graph TD
    subgraph Client ["Frontend (Next.js 16)"]
        UI["Chat & Upload UI"]
        Cookies["Owner Token Cookie (X-OWNER-TOKEN)"]
    end

    subgraph API ["FastAPI Backend"]
        Auth["Auth & Rate Limiting (API Key + Owner Token)"]
        Ingest["Background Ingestion Worker"]
        Retrieve["Hybrid Retrieval Engine"]
        LLM["LangChain + Groq (LLaMA 3.3)"]
    end

    subgraph Data ["PostgreSQL 16 + pgvector"]
        VectorTable["Chunks Table (Vector 768)"]
        FTSIndex["TSVECTOR Column (GIN Index)"]
        JobsTable["Jobs Table"]
    end

    UI -->|"1. Upload Files (Multipart)"| Auth
    Auth -->|"2. Spawn Task & Return job_id"| Ingest
    Ingest -->|"Extract & OCR"| Docling["Docling + EasyOCR"]
    Docling -->|"Hybrid Chunk"| Chunker["Hybrid Chunker"]
    Chunker -->|"Embed (768-dim)"| BGE["BGE-Base Model"]
    BGE -->|"Store Vector + TSVECTOR"| Data

    UI -->|"3. Poll Status (/status/{job_id})"| Auth
    Auth -->|"Check Progress"| JobsTable

    UI -->|"4. Ask Question (/qna)"| Auth
    Auth -->|"Query"| Retrieve
    Retrieve -->|"A. Dense Cosine Search (< 0.5)"| VectorTable
    Retrieve -->|"B. Sparse Keyword Search (ts_rank_cd)"| FTSIndex
    VectorTable -->|"Ranked List 1"| RRF["Reciprocal Rank Fusion (RRF)"]
    FTSIndex -->|"Ranked List 2"| RRF
    RRF -->|"Fused Candidates"| Reranker["Cross-Encoder Reranker"]
    Reranker -->|"Top-5 Re-ranked Chunks"| LLM
    LLM -->|"5. Answer + Retrieved Filenames"| UI
```

---

## 🧠 Retrieval Pipeline Details

```mermaid
sequenceDiagram
    participant User as User / Frontend
    participant API as FastAPI Backend
    participant DB as PostgreSQL (pgvector + TSVECTOR)
    participant RRF as Reciprocal Rank Fusion
    participant Rerank as Cross-Encoder Reranker
    participant Groq as Groq LLM API

    User->>API: POST /qna (query, job_id) [X-API-KEY, X-OWNER-TOKEN]
    API->>API: Verify Ownership & API Key
    
    par Dense Vector Search
        API->>DB: Cosine distance query (< 0.5) limit 20
        DB-->>API: Vector search results
    and Sparse Keyword Search
        API->>DB: tsvector @@ websearch_to_tsquery limit 20
        DB-->>API: Keyword search results
    end

    API->>RRF: Fuse ranked lists with RRF formula (k=60)
    RRF-->>API: Fused chunk candidates
    API->>Rerank: Score (query, chunk_text) pairs
    Rerank-->>API: Top 5 highest scoring chunks
    API->>Groq: Generate answer with context block & sources prompt
    Groq-->>API: Grounded response text
    API-->>User: { answer, sources: [{ filename }] }
```

When retrieval returns no chunks, the API returns a deterministic no-evidence answer without calling Groq. Exhausted provider retries return a stable `502 PROVIDER_ERROR`; database errors on the Q&A path use a generic message rather than the database exception text.

---

## 🚦 Quick Start

### Prerequisites
- [Docker & Docker Compose](https://docs.docker.com/get-docker/) **(Recommended)**
- *Or for local development:* Python >= 3.12, Node.js >= 20, PostgreSQL 16 with `pgvector`, `uv`, and the system `libmagic` library required by `python-magic`.
- A Groq API key from [console.groq.com](https://console.groq.com/keys), plus a configured `GROQ_MODEL`. The frontend proxy separately needs `BACKEND_API_KEY` set to the same value as the backend's `API_KEY`.

---

### Method 1: One-Command Docker Compose (Recommended)

1. **Clone the repository:**
   ```bash
   git clone https://github.com/Shreyansh-kushw/Context-Engine.git
   cd Context-Engine
   ```

2. **Configure environment variables:**
   Create `.env` in the root folder:
   ```env
   DATABASE_URL=postgresql+asyncpg://postgres:postgrespassword@db:5432/context_engine
   DATABASE_URL_ALEMBIC=postgresql+psycopg://postgres:postgrespassword@db:5432/context_engine
   GROQ_API_KEY=gsk_your_groq_api_key_here
   GROQ_MODEL=llama-3.3-70b-versatile
   API_KEY=your_secure_api_key_here
   ```

    Create `frontend/.env.local` (the Compose service uses the backend service name):
   ```env
   BACKEND_API_URL=http://backend:8000
   ```
    Set `API_KEY` in the root `.env`; Compose passes it to the frontend as `BACKEND_API_KEY`. The example PostgreSQL username/password are development credentials; replace them before exposing the database outside a local machine.

3. **Launch the stack:**
   ```bash
   docker compose up --build
   ```

4. **Run database migrations inside the backend container:**
   ```bash
   docker compose exec backend uv run alembic upgrade head
   ```

5. **Open [http://localhost:3000](http://localhost:3000)** in your browser!

---

### Method 2: Manual Local Development

#### 1. Database Setup
Make sure PostgreSQL is running locally and enable the vector extension:
```sql
CREATE DATABASE context_engine;
\c context_engine;
CREATE EXTENSION IF NOT EXISTS vector;
```

#### 2. Backend Setup
```bash
# Install dependencies with uv
uv sync

# Run database migrations
uv run alembic upgrade head

# Start FastAPI development server
uv run uvicorn main:app --reload --port 8000
```
*Swagger docs available at [http://localhost:8000/docs](http://localhost:8000/docs).*

#### 3. Frontend Setup
```bash
cd frontend

# Install the locked npm dependencies
npm ci

# Start Next.js development server
npm run dev
```
*Frontend available at [http://localhost:3000](http://localhost:3000).*

For local development, create a root `.env` containing `DATABASE_URL`, `DATABASE_URL_ALEMBIC`, `GROQ_API_KEY`, `GROQ_MODEL`, and `API_KEY`. Use `localhost` as the database hostname in the local database URLs. Create `frontend/.env.local` with `BACKEND_API_URL=http://localhost:8000` and `BACKEND_API_KEY` set to the same value as `API_KEY`. The local PostgreSQL database must have the `vector` extension enabled before running migrations.

### Retrieval Ablation

With the local PostgreSQL/pgvector database available, migrations applied, and the embedding and reranker models available to SentenceTransformers, reproduce the fixed v1 retrieval ablation from the repository root:

```bash
docker compose up -d db
uv run alembic upgrade head
uv run python -m eval.run
```

The runner seeds only the dedicated `eval-corpus-v1` job, measures vector-only, keyword-only, vector-first union, RRF, and reranked rankings, then writes measured results to `eval/results/v1-latest.json`. Recall@5 and MRR cover answerable questions; weak-evidence and unanswerable cases remain in per-question output for manual review. Answer and citation review fields are deliberately left pending because this runner does not generate or manually score answers. Do not treat this fixed synthetic corpus as representative of production retrieval.

Run recorded on 2026-12-22 against 36 synthetic chunks and 20 questions (16 answerable). Metrics are means across the answerable questions; latency is mean milliseconds per question on this local run.

| Variant | Recall@5 | MRR |
|---|---:|---:|
| Vector-only | 0.96875 | 0.93750 |
| Keyword-only | 0.28125 | 0.31250 |
| Vector-first deduplicated union (pre-RRF) | 0.96875 | 0.93750 |
| RRF over the same vector and keyword candidates | 0.96875 | 0.96875 |
| Vector-first union with reranking | 1.00000 | 0.96875 |
| RRF with reranking | 1.00000 | 0.96875 |

| Stage | Mean latency (ms/question) |
|---|---:|
| Query embedding | 36.41 |
| Vector search | 826.87 |
| Keyword search | 121.25 |
| Vector-first union construction | 0.02 |
| RRF | 0.03 |
| Rerank vector-first union | 213.13 |
| Rerank RRF candidates | 216.64 |

These are measurements from one small synthetic set and one local run, not evidence of production quality or general performance. Manual answer, citation, and abstention review remains pending; no generation-quality claim is made.

### Limits and Failure Behavior

- Up to 10 files per upload; each file is limited to 25 MiB and the total request to 100 MiB.
- PDFs are limited to 100 pages. Images are limited to 10,000 pixels in either dimension.
- The configured extracted-text limit is 10 MiB. Enforcement is not a uniform aggregate cap across all parser paths; PDF batching checks each 10-page batch.
- Upload validation and background-task scheduling currently happen file by file. If a later file in a batch is invalid, an earlier file may already be staged or scheduled; batch preflight is not atomic.
- Once ingestion starts, a file-processing failure marks the job failed and Q&A is unavailable for that job, even if other files produced chunks. The job does not expose a partial-success state, and failed jobs are not queryable.
- Ingestion uses in-process background tasks. Work is not durable across backend restarts.
- A Q&A result lists filenames for retrieved chunks, not validated citations for individual answer claims. Empty retrieval returns a fixed no-evidence answer without calling Groq. Provider retry exhaustion returns `502 PROVIDER_ERROR` with a generic message.

No fixed retrieval evaluation or latency benchmark is included, so this README makes no retrieval-quality or performance claims.

---

## 📡 API Endpoints Reference

All endpoints require the `X-API-KEY` header and `X-OWNER-TOKEN` header.

| Method | Endpoint | Description | Rate Limit |
|---|---|---|---|
| `POST` | `/upload-files` | Upload documents and trigger async background ingestion | 5 / min |
| `GET` | `/status/{job_id}` | Check job ingestion status (`Processing`, `Success`, `Failed`) | — |
| `POST` | `/qna` | Query context engine for a specific `job_id` | 10 / min |

---

### Sample Requests

#### 1. Upload Documents
```bash
curl -X POST 'http://localhost:8000/upload-files' \
  -H 'X-API-KEY: your_api_key' \
  -H 'X-OWNER-TOKEN: owner_session_token' \
  -F 'files=@report.pdf' \
  -F 'files=@diagram.png'
```
**Response (200 OK):**
```json
{
  "job_id": "8f9a2c1e7b4d3a0f5e6d7c8b9a0f1e2d",
  "message": "Files uploaded successfully"
}
```

#### 2. Check Processing Status
```bash
curl -X GET 'http://localhost:8000/status/8f9a2c1e7b4d3a0f5e6d7c8b9a0f1e2d' \
  -H 'X-API-KEY: your_api_key' \
  -H 'X-OWNER-TOKEN: owner_session_token'
```
**Response (200 OK):**
```json
"Success"
```

#### 3. Ask Questions (Q&A)
```bash
curl -X POST 'http://localhost:8000/qna' \
  -H 'X-API-KEY: your_api_key' \
  -H 'X-OWNER-TOKEN: owner_session_token' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are the quarterly performance metrics?",
    "job_id": "8f9a2c1e7b4d3a0f5e6d7c8b9a0f1e2d"
  }'
```
**Response (200 OK):**
```json
{
  "answer": "[Answer based on the retrieved document context]",
  "sources": [
    {
      "filename": "report.pdf"
    }
  ]
}
```

---

## 🗄️ Database Schema

```mermaid
erDiagram
    JOBS {
        string job_id PK
        string owner_token
        int total_files
        int succeeded
        json failed_files
        string status
    }
    CHUNKS {
        int id PK
        string job_id FK
        string source_filename
        text chunk_text
        vector_768 embedding
        tsvector chunk_tsv
    }
    JOBS ||--o{ CHUNKS : "contains"
```

---

## 📂 Project Directory Structure

```
Context-Engine/
├── app/
│   ├── database/             # Async database engine, session local & Base
│   ├── models/               # SQLAlchemy models (Chunks & Jobs)
│   ├── schema/               # Pydantic request & response schemas
│   ├── services/
│   │   ├── chunker.py        # Docling HybridChunker & HF Tokenizer
│   │   ├── embedder.py       # SentenceTransformers embedding generation
│   │   ├── reranker_service.py # Cross-Encoder reranking model
│   │   ├── llm_service.py    # LangChain prompt chain & Groq API client
│   │   └── pipelines.py      # Ingestion & Hybrid Retrieval pipelines
│   └── utils/
│       ├── auth.py           # APIKeyHeader & Owner token authentication
│       ├── config.py         # Pydantic Settings configuration
│       ├── file_validator.py # MIME type & file size validation
│       └── retrieval_utils.py # Reciprocal Rank Fusion (RRF) logic
├── frontend/
│   ├── app/                  # Next.js App Router (upload, chat, layout)
│   ├── components/           # UI components (chat bubbles, dropzone, aurora)
│   ├── lib/                  # API client, auth headers, cookies helpers
│   ├── dockerfile            # Multi-stage production Next.js Dockerfile
│   └── package.json          # Frontend dependencies
├── alembic/                  # Database migration versions
├── upload_files/             # Staging directory for incoming files
├── docker-compose.yml        # Full-stack Docker Compose configuration
├── dockerfile                # Backend container Dockerfile
├── pyproject.toml            # Python dependencies (uv)
└── uv.lock                   # Lockfile for reproducible Python builds
```

---

## 🧪 Implementation Notes

- Vector retrieval selects up to 20 job-scoped chunks below a cosine-distance threshold of `0.5`; keyword retrieval selects up to 20 English full-text matches. RRF combines the lists and the cross-encoder returns up to five chunks for generation.
- Embeddings and reranking run with local SentenceTransformers models. Docker builds download/cache these model artifacts; a local first run may also need model-cache access or network access.
- Ingestion is handled by FastAPI background tasks in the backend process. It is a demo-oriented design without durable queueing or restart recovery.
- The repository does not yet include a labelled evaluation corpus or measured Recall@5, MRR, answer correctness, or stage latency. Hybrid retrieval and reranking are implemented, but their benefit has not been established by a reproducible experiment.

---

## 🛡️ License

This project is licensed under the [MIT License](LICENSE).