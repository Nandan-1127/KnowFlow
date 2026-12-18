# KnowFlow AI

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](#tech-stack)
[![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)](#tech-stack)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](#tech-stack)
[![Postgres](https://img.shields.io/badge/Postgres-pgvector-336791?logo=postgresql&logoColor=white)](#tech-stack)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![CI](https://github.com/Nandan-1127/KnowFlow/actions/workflows/ci.yml/badge.svg)](https://github.com/Nandan-1127/KnowFlow/actions/workflows/ci.yml)

A self-hosted app for asking questions about your own documents and getting answers that **cite the passages they came from**. It also includes tooling to compare chunking and retrieval settings side by side and to score retrieval quality against labelled questions.

FastAPI + Postgres/pgvector on the backend, React on the frontend. Built to run on a CPU-only, 8 GB RAM machine with no paid services required.


## Screenshots

<table>
  <tr>
    <td align="center">
      <strong>Overview Dashboard</strong><br/>
      <img src="docs/screenshots/overview.jpeg" width="420"/>
    </td>
    <td align="center">
      <strong>Knowledge Bases</strong><br/>
      <img src="docs/screenshots/knowledgebases.jpeg" width="420"/>
    </td>
  </tr>
  <tr>
    <td align="center">
      <strong>AI Assistant</strong><br/>
      <img src="docs/screenshots/assistant.jpeg" width="420"/>
    </td>
    <td align="center">
      <strong>Pipeline Studio</strong><br/>
      <img src="docs/screenshots/pipeline.jpeg" width="420"/>
    </td>
  </tr>
  <tr>
    <td align="center">
      <strong>Evaluation Lab</strong><br/>
      <img src="docs/screenshots/evaluationlab.jpeg" width="420"/>
    </td>
    <td align="center">
      <strong>Observability</strong><br/>
      <img src="docs/screenshots/observability.jpeg" width="420"/>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <strong>Documentation</strong><br/>
      <img src="docs/screenshots/documentation.jpeg" width="650"/>
    </td>
  </tr>
</table>


## Contents

- [Features](#features)
- [How a question is answered](#how-a-question-is-answered)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Using the app](#using-the-app)
- [Configuration](#configuration)
- [Optional: neural models](#optional-neural-models)
- [Optional: LLM answers](#optional-llm-answers)
- [API](#api)
- [Testing](#testing)
- [Deployment notes](#deployment-notes)
- [Maintenance](#maintenance)
- [Limitations](#limitations)
- [License](#license)

## Features

- **Accounts and workspaces**: email/password sign-up, with every user's data kept separate. Other users' resources answer `404`.
- **Knowledge bases** from PDF (text layer), DOCX, TXT, Markdown or pasted text, with fixed, recursive or structure-aware chunking and configurable size and overlap. Chunks keep page and section metadata.
- **Background ingestion**: each document moves from `queued` to `processing` to `ready` or `failed`, with a readable reason. Uploads are type-checked by content and size-limited while they stream in.
- **Retrieval**: dense (pgvector), BM25, hybrid or Reciprocal Rank Fusion, with metadata filters (document, section, page range) and three reranker modes: none, a lexical heuristic (default) or a neural cross-encoder (optional).
- **Embedding models per knowledge base**: a built-in hashed baseline by default, MiniLM or BGE-small optionally, with a re-embed job that adds vectors for a new model without re-chunking.
- **Assistant**: chat with citations and a step-by-step trace of how each answer was produced. Uses any OpenAI-compatible LLM if configured, otherwise returns an extractive answer built from the retrieved passages.
- **Studio**: compare 2 to 4 retrieval or chunking variants on the same query.
- **Evaluation**: precision@k, recall@k, MAP, MRR and nDCG over labelled datasets (chunk-level or document-level labels), with an optional LLM judge.
- **Observability**: stored traces with per-step timings, the models used and fallback warnings. Traces never store API keys or chunk text.

## How a question is answered

Each question runs through a LangGraph state graph:

1. **Rewrite** a follow-up into a standalone query using the conversation history.
2. **Classify** the question and **decompose** comparisons into sub-queries.
3. **Retrieve** with the chosen method, then optionally **rerank**.
4. **Assess evidence** (keyword coverage). If it is weak, broaden the query and retry, up to `max_retries` times.
5. **Generate** a cited answer with the configured LLM, or fall back to an extractive answer.
6. **Finalize** and store the trace.

Steps 1, 2 and 4 are rule-based (patterns and keyword coverage), not a language model. Defaults for a new conversation: hybrid retrieval, top-k 6, heuristic reranking, up to 2 retries.

## Architecture

```mermaid
flowchart TD
  B["Browser: React + Vite + TanStack Router"] -->|"/api (Vite proxy)"| A["FastAPI"]
  A --> DB[("Postgres + pgvector")]
  A --> F["Local file storage (var/uploads)"]
  A -->|background tasks| I["Ingestion: extract, chunk, embed"]
  I --> E["hashed-128 (default) or MiniLM / BGE (optional ml extra)"]
  I --> DB
  A --> G["LangGraph query pipeline"]
  subgraph G2["Pipeline steps"]
    r[rewrite] --> c[classify] --> d[decompose] --> ret[retrieve] --> rr[rerank] --> ev[assess evidence] --> gen[generate] --> fin[finalize]
    ev -.->|weak evidence| retry[rewrite and retry] --> ret
  end
  G --- G2
  gen -.->|if configured| L["OpenAI-compatible LLM"]
```

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2 (async), asyncpg, Alembic, LangGraph |
| Database | PostgreSQL 16 with pgvector |
| Document parsing | pypdf, pdfplumber, python-docx |
| Auth | Argon2 password hashing, JWT access tokens, rotating `httpOnly` refresh cookie |
| Frontend | React 19, Vite, TanStack Router and Query, Tailwind CSS, shadcn/ui (Radix), Recharts |
| Optional ML | sentence-transformers (MiniLM / BGE embeddings, cross-encoder reranker) |
| Testing | pytest, ruff, ESLint, TypeScript, Playwright (smoke test) |
| CI | GitHub Actions (backend with a pgvector service, frontend, optional end-to-end) |

## Project structure

```
backend/
  app/
    api/v1/            FastAPI routers
    core/              settings, security, dependencies
    db/                database session and base
    models/            SQLAlchemy models
    repositories/      database access, scoped to the caller's workspace
    schemas/           Pydantic request and response models
    scripts/           one-off maintenance scripts (backfill of BM25 term statistics)
    services/
      ingestion/       extract, chunk, embed pipeline
      rag/             embeddings, BM25, dense search, fusion, reranking, retrieval, metrics
      graph/           query state machine and LangGraph wiring
      llm/             provider client, prompts, extractive answer, judge
      evaluation/      relevance labels and run scoring
      studio/          experiments and hidden variant knowledge bases
      storage/         file storage (local-disk adapter)
  alembic/versions/    database migrations (6)
  scripts/             benchmark_embeddings, cleanup_orphans, llm_smoke, print_graph
  tests/               pytest suite
frontend/
  src/routes/          file-based routes (TanStack Router)
  src/components/      assistant, auth, evaluation, knowledge, studio, shared UI
  src/lib/api/         typed client, query hooks, generated schema types
  e2e/                 Playwright smoke test
  scripts/             endpoint checker (npm run check:endpoints)
  openapi.json         committed API schema used to generate the types
fixtures/
  golden/              frozen reference outputs used by the parity tests
  graph/               scripted retrieval results for the graph tests
  inputs/              sample documents and questions
  paraphrase/          small corpus for the embedding benchmark
scripts/               scan_secrets.py (secret scanner, also covered by tests)
.github/workflows/     CI
docker-compose.yml     Postgres + pgvector for local development
.env.example           all settings, with explanations
LICENSE                MIT
```

## Getting started

**Requirements**: Docker (for Postgres only), Python 3.11+ (3.12 recommended), Node.js 20.19+ or 22.12+.

Commands start from the repository root and are written for bash. On PowerShell, activate the venv with `.venv\Scripts\Activate.ps1` and run chained commands one per line.

**1. Configure and start the database**

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste the output as JWT_SECRET= in .env
docker compose up -d --wait db
```

`JWT_SECRET` is required and must be at least 32 characters. If port 5432 is taken, change both `POSTGRES_PORT` and the port inside `DATABASE_URL`.

**2. Start the backend**

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000     # API docs at http://localhost:8000/docs
```

**3. Start the frontend** (a second terminal, from the repository root)

```bash
cd frontend
npm ci
npm run dev                                   # http://localhost:5173, proxies /api to :8000
```

Register with a normal-looking address such as `you@example.com` (reserved endings like `.test` are rejected), then log in: registering does not sign you in. No email is sent; the password reset link is printed in the backend log.

New knowledge bases use the **hashed-128** embedding by default. It is feature hashing, not a neural model, and needs no extra install. Without an LLM configured, answers are extractive, and their trace shows a `warning` status. That is expected.

## Using the app

1. **Knowledge Bases**: create one (pick a chunking strategy and embedding model), then add documents. Wait for them to show `ready`. A small file such as `frontend/e2e/fixtures/retry-policy.txt` is enough to try it.
2. **Assistant**: start a conversation on that knowledge base and ask a question. Open the inspector to see the evidence, the rewritten query and each step's timing.
3. **Studio**: enter one query and 2 to 4 variants, then compare rankings and latency side by side. "Best" means the highest mean top-3 score, which is a score, not measured relevance.
4. **Evaluation**: create a dataset, mark relevant chunks or documents for each question, run it, and read precision, recall, MAP, MRR and nDCG.
5. **Observability**: browse stored traces and aggregate latency.
6. **Documentation**: an in-app page explaining what is a real model and what is a heuristic, plus the configuration reference.

## Configuration

All settings are environment variables, read from the process or from `.env` in the repository root. See [.env.example](.env.example) for comments.

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | Async Postgres connection string (must start with `postgresql+asyncpg://`) | local Docker database |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | Used by `docker-compose.yml` for the local database | `knowflow`, `knowflow`, `knowflow`, `5432` |
| `JWT_SECRET` | Token signing secret, 32+ characters (**required**) | empty |
| `ALLOW_REGISTRATION` | Open sign-up. Set `false` when deployed (sign-up then answers 403) | `true` |
| `COOKIE_SECURE` | Set `true` when served over HTTPS | `false` |
| `FRONTEND_URL` | Base of the password reset link | `http://localhost:5173` |
| `STORAGE_BACKEND`, `STORAGE_DIR` | Where uploaded files are stored (only `local` exists) | `local`, `var/uploads` |
| `MAX_UPLOAD_MB` | Upload size limit | `10` |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Optional OpenAI-compatible LLM (all three required to enable) | empty |
| `HF_HOME` | Optional cache folder for downloaded models | library default |
| `EMBED_BATCH_SIZE` | Texts per encoder call; lower it if memory is tight | `16` |
| `APP_NAME` | API display name | `KnowFlow API` |

Optional tuning settings that are not listed in `.env.example` but can be set the same way: `ACCESS_TOKEN_MINUTES` (15), `REFRESH_TOKEN_DAYS` (14), `RESET_TOKEN_MINUTES` (30), `LLM_TIMEOUT_S` (30), `LLM_MAX_RETRIES` (3, applied to 429 and 5xx only) and `LLM_MAX_OUTPUT_TOKENS` (700).

## Optional: neural models

Neural embeddings (MiniLM, BGE) and the neural cross-encoder reranker need the `ml` extra. Install CPU-only PyTorch first, from `backend/` with the venv active:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -e ".[dev,ml]"
```

Restart the API and reload the page. You can then pick a semantic model for a knowledge base, or set **Reranking** in the Assistant, Studio or Evaluation. Models download on first use (roughly 90 to 130 MB each). The app asks the server what is installed (`GET /capabilities`) and disables options that are not available. There is no silent fallback if a neural model cannot load.

## Optional: LLM answers

Set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` in `.env` for any OpenAI-compatible provider (use a model name from the provider's current list), then restart the API. Check the connection with `python -m scripts.llm_smoke` from `backend/`.

> Your questions and the retrieved passages are sent to the provider. Free tiers may log or train on them, so check the provider's terms before using private documents. Never commit `.env`.

## API

Interactive documentation is served at `/docs` (Swagger UI) while the backend runs. The committed schema is `frontend/openapi.json`.

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/forgot-password`, `/auth/reset-password`; `GET /auth/me` |
| Workspaces | `GET/POST /workspaces`, `GET /workspaces/{id}/stats` |
| Knowledge bases | `POST /knowledge-bases`, `GET/PATCH/DELETE /knowledge-bases/{id}`, `GET /knowledge-bases/{id}/chunks`, `POST /knowledge-bases/{id}/embeddings` (re-embed) |
| Documents | `POST /uploads`, `GET /files/{id}`, `GET/POST /knowledge-bases/{id}/documents`, `POST /documents/{id}/reprocess`, `POST /documents/{id}/chunk-preview`, `DELETE /documents/{id}` |
| Conversations | `POST /conversations`, `GET/DELETE /conversations/{id}`, `POST /conversations/{id}/messages` |
| Studio | `POST /experiments`, `GET/DELETE /experiments/{id}` |
| Evaluation | `POST /datasets`, `GET/PATCH/DELETE /datasets/{id}`, `POST /datasets/{id}/runs`, `DELETE /runs/{id}` |
| Traces | `GET /traces/{id}`, `GET /workspaces/{id}/traces`, `GET /workspaces/{id}/traces/stats` |
| System | `GET /health` (process liveness only, does not check the database), `GET /capabilities` |

## Testing

```bash
# backend/ (venv active, database running)
pip install ruff                           # linter used by CI; not part of the dev extra
ruff check .
alembic upgrade head && alembic check
pytest -q                                  # uses a separate <database>_test database

# frontend/
npx tsc --noEmit
npm run lint
npm run check:endpoints
npm run build
```

- **Parity tests** compare the chunker, hashed embeddings, BM25, fusion, metrics, heuristic reranker and query nodes against frozen outputs in `fixtures/golden/`. Do not edit those files to make a test pass.
- Tests that need the real ML models are skipped unless you run `RUN_MODEL_TESTS=1 pytest -m models -q` (PowerShell: `$env:RUN_MODEL_TESTS="1"`).
- `.github/workflows/ci.yml` runs the backend job (lint, migrate, `alembic check`, tests, against a `pgvector/pgvector:pg16` service) and the frontend job (type check, lint, endpoint check, build) on every push and pull request. A Playwright job can be started manually from the Actions tab.

**Last full run (2026-12-18, Ubuntu 24, Python 3.12, Node 22, PostgreSQL 16 with pgvector 0.6):** `ruff` clean, `alembic check` clean, backend **531 passed, 6 skipped** (real-model tests) and **1 expected failure** (a strict `xfail` that documents a known gap between `hashed-128` and the reference vectors in the dense golden results). Frontend: `tsc`, ESLint, endpoint check and production build all pass.

**End-to-end smoke test (optional).** With the database, API and Vite dev server running, from `frontend/`:

```bash
npm run e2e:install     # once: installs Playwright and Chromium
npm run e2e
```

It registers a new `e2e-...@example.com` user in your development database.

## Deployment notes

- Set `ALLOW_REGISTRATION=false`, `COOKIE_SECURE=true` (HTTPS only), a strong `JWT_SECRET`, and your real `FRONTEND_URL`.
- Run `alembic upgrade head` as a release step, then start the API with `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
- Build the frontend with `npm run build` and serve `frontend/dist` as static files.
- Serve the frontend and API from **one origin**, with a reverse proxy mapping `/api` to the FastAPI server and stripping the `/api` prefix (the same thing the Vite dev proxy does). The API does not enable CORS, and the refresh cookie is `SameSite=Lax`.
- Use a managed Postgres with the `pgvector` extension, or run the `pgvector/pgvector:pg16` image. Change the default database password.
- Uploaded files are stored on local disk (`STORAGE_DIR`); put it on a persistent volume. On a host with an ephemeral disk they disappear on restart.
- Ingestion runs as background tasks inside the API process, so a restart can interrupt it.
- There is no rate limiting.
- Neural models need PyTorch and the model in memory on top of the API. On a small host, stay with `hashed-128` and either extractive answers or an LLM through an API key.

## Maintenance

- **Regenerate API types** after changing routes or schemas. From `backend/`:
  ```bash
  python -c "import json; from app.main import app; json.dump(app.openapi(), open('../frontend/openapi.json','w'), indent=2, sort_keys=True)"
  ```
  Then from `frontend/`: `npm run gen:api && npm run check:endpoints`.
- **Orphaned uploads**: from `backend/`, `python -m scripts.cleanup_orphans` is a dry run; add `--no-dry-run` to delete.
- **Embedding benchmark**: `python scripts/benchmark_embeddings.py` from `backend/` writes `var/BENCHMARK.md`.
- **Stop the database**: `docker compose down` keeps your data. `docker compose down -v` **deletes the database volume**, including every account, knowledge base and conversation.

## Limitations

**Heuristic, not AI, by default**

- `hashed-128` is feature hashing, not a neural embedding.
- Query rewriting, classification, decomposition and routing are rule-based.
- Evidence assessment is a keyword-coverage check, not a model.
- Without a working LLM, answers are extractive: sentences taken from the retrieved passages. The UI says so.
- "Best variant" in Studio means the highest mean top-3 score. That is a score, not measured relevance. The LLM judge is a model's opinion.

**Not supported**

- No OCR: scanned PDFs without a text layer are rejected.
- No MFA, no social sign-in, no email sending or email verification.
- No CORS: use the Vite proxy or a single reverse proxy.

**Security and privacy**

- Sign-up is open to anyone who can reach the server unless `ALLOW_REGISTRATION=false`.
- An access token stays valid for up to 15 minutes after logout.
- If you configure a hosted LLM, your questions and retrieved passages are sent to it.

**Known gaps**

- Chunking comparisons in Studio build real hidden copies of a knowledge base (up to 300 chunks per document). Chunk-level labels do not carry over to those copies.
- LangGraph checkpoints are in memory and per request.
- A document still queued when the server restarts can stay queued; reprocess it.

**Verified only with mocks**

- LLM answers, the judge and fallbacks are tested with a fake provider or mocked HTTP.
- Neural embeddings and the cross-encoder are tested with fake encoders in CI. Real-model tests are opt-in.

## License

MIT, see [LICENSE](LICENSE).
