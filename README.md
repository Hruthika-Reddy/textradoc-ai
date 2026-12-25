# TextraDoc AI

**AI document intelligence and RAG chatbot: upload documents, ask questions, and get answers you can verify, with page references.**

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)
![React 18](https://img.shields.io/badge/React-18-20232A?logo=react&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-strict-3178C6?logo=typescript&logoColor=white)
![PostgreSQL 16 + pgvector](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Redis 7](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

<img src="docs/screenshots/citation.webp" alt="An answer with its citation opened at the highlighted passage in the PDF" width="100%">

TextraDoc AI is a full-stack retrieval-augmented generation (RAG) application. It
extracts text from uploaded files, splits it into searchable chunks, embeds them, finds
the passages relevant to each question, and has an AI model answer from those passages
only. Answers cite the document and page, and one click opens the source with the
passage highlighted.

It also turns documents into summaries, flashcards, quizzes, glossaries and mind maps,
writes timed practice tests from them, and tracks scores and weak topics.

**Contents:** [Features](#features) · [Requirements](#project-requirements-and-how-they-are-met) · [Engineering highlights](#engineering-highlights) · [Architecture](#architecture) · [Quick start](#quick-start) · [How a question is answered](#how-a-question-is-answered) · [API](#api-overview) · [Tests and CI](#tests-and-ci) · [Deployment](#deployment) · [Configuration](#configuration) · [Project layout](#project-layout) · [Troubleshooting](#troubleshooting) · [Known limitations](#known-limitations)

## Features

The screenshots show the running app with sample documents and a demo account.

### Ask questions, get cited answers

Answers stream in with a short direct reply first, then the details. Facts carry
numbered citations, and a second AI pass scores how well the answer is supported.
**Explain simpler** rewrites an answer in plain words, and **Practice this** builds a
test from the documents it used. Ask in any language, by typing or by voice, and the
answer comes back in the same language. Conversations are saved, searchable and
exportable as Markdown.

<table>
<tr>
<td width="50%"><img src="docs/screenshots/compare.webp" alt="Compare documents" width="100%"><br><sub><b>Compare documents.</b> Side-by-side tables with citations. Statements the sources don't support are flagged.</sub></td>
<td width="50%"><img src="docs/screenshots/not-found.webp" alt="No guessing" width="100%"><br><sub><b>No guessing.</b> When the documents don't contain the answer, the app says so and suggests questions they can answer.</sub></td>
</tr>
</table>

### Manage documents

Upload PDF, Word, PowerPoint, text, Markdown or CSV files, or import a web page. Scanned
pages are read with OCR, processing progress is shown live, and duplicates are detected.

<table>
<tr>
<td width="50%"><img src="docs/screenshots/dashboard.webp" alt="Dashboard" width="100%"><br><sub><b>Dashboard.</b> Documents, their status and recent conversations at a glance.</sub></td>
<td width="50%"><img src="docs/screenshots/documents.webp" alt="Documents" width="100%"><br><sub><b>Documents.</b> Drag-and-drop upload, search, filters, download, reprocess and delete.</sub></td>
</tr>
</table>

### Turn documents into study material

An overview is written automatically after each upload. The rest is generated on
request, in the document's own language.

<table>
<tr>
<td width="50%"><img src="docs/screenshots/insights-overview.webp" alt="Overview" width="100%"><br><sub><b>Overview.</b> Summary, key topics, named entities and suggested questions.</sub></td>
<td width="50%"><img src="docs/screenshots/insights-flashcards.webp" alt="Flashcards" width="100%"><br><sub><b>Flashcards.</b> Key points as cards, each marked "I know this" or "Still learning".</sub></td>
</tr>
</table>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/insights-quizzes.webp" alt="Quizzes" width="100%"><br><sub><b>Quizzes.</b> Multiple-choice questions with explained answers.</sub></td>
<td width="50%"><img src="docs/screenshots/insights-mind-map.webp" alt="Mind map" width="100%"><br><sub><b>Mind map.</b> The document's structure as a collapsible outline.</sub></td>
</tr>
</table>

<details>
<summary><b>Glossary</b></summary>

<img src="docs/screenshots/insights-glossary.webp" alt="Glossary of the important terms in a document" width="100%">

</details>

### Practice tests and progress

Choose up to 5 documents, 5 to 20 questions, a difficulty and a timer. The test submits
itself when time runs out.

<table>
<tr>
<td width="50%"><img src="docs/screenshots/practice.webp" alt="Create a test" width="100%"><br><sub><b>Create a test.</b> Questions are written by the AI from the chosen documents.</sub></td>
<td width="50%"><img src="docs/screenshots/practice-question.webp" alt="Take the test" width="100%"><br><sub><b>Take the test.</b> Timer, question navigator, and answers you can change until you submit.</sub></td>
</tr>
</table>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/practice-results.webp" alt="Results" width="100%"><br><sub><b>Results.</b> Score, topics to review, and every answer with an explanation.</sub></td>
<td width="50%"><img src="docs/screenshots/progress.webp" alt="Progress" width="100%"><br><sub><b>Progress.</b> Score history, weak and strong topics, and an activity streak. Private to each user.</sub></td>
</tr>
</table>

### Work together

Each workspace is a separate collection of documents that can be shared with people as
**owner**, **editor** or **viewer**. Invitations are sent by email.

<table>
<tr>
<td width="50%"><img src="docs/screenshots/workspace.webp" alt="Workspace" width="100%"><br><sub><b>Workspace.</b> Members, roles and email invitations.</sub></td>
<td width="50%"><img src="docs/screenshots/notes.webp" alt="Notes" width="100%"><br><sub><b>Notes.</b> Useful answers pinned for everyone in the workspace, with their sources.</sub></td>
</tr>
</table>

### Dark mode and mobile

<table>
<tr>
<td width="56%">
<img src="docs/screenshots/dark-mode.webp" alt="Dark mode" width="100%">
</td>
<td width="22%">
<img src="docs/screenshots/mobile-chat.webp" alt="Chat on a phone" width="100%">
</td>
<td width="22%">
<img src="docs/screenshots/mobile-flashcards.webp" alt="Flashcards on a phone" width="100%">
</td>
</tr>
</table>

<details>
<summary><b>More screens:</b> landing page and settings</summary>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/landing.webp" alt="Landing page" width="100%"><br><sub><b>Landing page.</b> What visitors see before signing in.</sub></td>
<td width="50%"><img src="docs/screenshots/settings.webp" alt="Settings" width="100%"><br><sub><b>Settings.</b> Theme, voice options, account and keyboard shortcuts.</sub></td>
</tr>
</table>

</details>

## Project requirements and how they are met

| Requirement | Implementation |
| --- | --- |
| Upload and manage PDF or text documents | Drag-and-drop upload of PDF, DOCX, PPTX, TXT, Markdown and CSV, plus web pages by URL; list, filter, download, reprocess and delete; size and file-type validation; SHA-256 duplicate detection |
| Extract text, split into chunks, create embeddings | PyMuPDF and pdfplumber (with Tesseract OCR for scanned pages) in background Celery workers; structure-aware chunking at headings (parent sections + overlapping child chunks, tables never split); embeddings from Gemini, OpenAI or a local bge-m3 model, cached in Redis; live progress over Server-Sent Events |
| Search relevant passages for each question | Hybrid search: pgvector (HNSW) similarity + PostgreSQL full-text search, merged with Reciprocal Rank Fusion, optional cross-encoder re-ranking, and a confidence gate |
| Generate answers grounded in the documents | The LLM (Gemini, with OpenAI or Ollama as fallback) may only use the numbered sources, answers stream token by token, and a second LLM pass scores groundedness and flags unsupported sentences; with no relevant passage it answers "not found" instead of guessing |
| Show source document names or page references | Every claim carries a `[n]` citation naming the document and page; clicking it opens the PDF at that page with the passage highlighted |
| Document collections, chat history, access permissions | Workspaces (collections) with owner / editor / viewer roles and email invitations; saved, searchable, renamable conversation threads with Markdown export; access control enforced inside every retrieval SQL query |

**Stack used:** Python 3.12, FastAPI, React 18 + TypeScript, PostgreSQL 16 + pgvector,
Gemini API (OpenAI optional), Gemini / bge-m3 embeddings, PyMuPDF + pdfplumber. The
RAG pipeline is written directly rather than with LangChain (listed as optional), which
keeps every step (chunking, fusion, prompts, citations) visible and tested.

## Engineering highlights

- **Hybrid retrieval.** Dense vector search (pgvector HNSW) and Postgres full-text
  search fused with Reciprocal Rank Fusion, an optional cross-encoder re-ranker, and a
  confidence gate that answers "I couldn't find this in your documents" instead of guessing.
- **Grounded answers.** Answers stream over Server-Sent Events with `[n]` citations
  mapped back to document, page and bounding boxes. An LLM judge scores how well each
  answer is supported and flags sentences the sources don't back up.
- **Query router.** Questions are classified and answered with the right strategy:
  standard RAG, whole-document summaries (map-reduce), side-by-side comparisons, safe
  table queries over CSV data (pandas, no generated code), or multi-hop sub-questions.
- **Structure-aware ingestion.** Background workers parse, OCR, and split documents
  into parent sections and overlapping child chunks at headings, never splitting a
  table. SHA-256 deduplication, retries with backoff, live status over SSE.
- **Practice-test engine.** One LLM call writes the questions from the chosen documents
  (text budget shared across them); every question is validated, de-duplicated and has
  its options shuffled, and answers stay on the server until the attempt is marked.
  Topic-level scores feed the weak-topic dashboard.
- **Pluggable models.** Gemini, OpenAI or a local Ollama LLM with automatic fallback;
  local bge-m3 embeddings or hosted Gemini/OpenAI embeddings, cached in Redis. Hosted
  calls wait as long as the provider asks when rate limited.
- **Production practice.** Clean layering (routes → services → repositories), strict
  typing (mypy strict, TypeScript strict), httpOnly cookie auth with CSRF protection,
  access control inside every retrieval query, prompt-injection fencing, Redis rate
  limits, a semantic answer cache, request-id tracing and per-question cost and
  latency logs. CI runs lint, types, tests and image builds.

## Architecture

```mermaid
flowchart LR
  B["Browser<br/>React SPA"] -->|"same origin /api"| N["nginx<br/>(Vite in dev)"]
  N --> A["FastAPI API"]
  A --> P[("Postgres 16<br/>+ pgvector")]
  A --> R[("Redis<br/>broker, cache,<br/>rate limits, pub/sub")]
  R -->|Celery tasks| W["Celery worker<br/>ingestion, insights"]
  W --> P
  A --> S[("Uploads<br/>volume or S3")]
  W --> S
  A --> L["LLMs: Gemini, OpenAI,<br/>Ollama (fallback chain)"]
  W --> L
  A --> E["Embeddings: Gemini / OpenAI<br/>or local bge-m3"]
  W --> E
```

The browser only talks to its own origin, so the httpOnly auth cookies stay
first-party. Heavy work never runs inside a request: uploads and insights are
queued for the worker, which reports progress through Redis pub/sub to Server-Sent
Events. Route handlers hold no business logic.

| Layer | Technology |
| --- | --- |
| API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + asyncpg, Alembic |
| Data | PostgreSQL 16 + pgvector (HNSW), Redis 7 |
| Jobs | Celery (Redis broker) |
| Parsing | PyMuPDF, pdfplumber, Tesseract OCR, python-docx, python-pptx, trafilatura |
| AI | Gemini / OpenAI / Ollama LLMs; Gemini, OpenAI or bge-m3 embeddings; bge-reranker-v2-m3; faster-whisper |
| Web | React 18, TypeScript, Vite, Tailwind CSS v4, TanStack Query, Zustand, React Router, Recharts |
| Ops | Docker Compose, nginx, GitHub Actions |

## Quick start

Needs Docker Desktop.

```bash
cp .env.example .env          # set JWT_SECRET_KEY and GEMINI_API_KEY
docker compose up --build
```

| URL | What |
| --- | --- |
| http://localhost:5173 | Web app |
| http://localhost:8000/api/v1/docs | Swagger UI |

`docker compose up` starts Postgres + pgvector and Redis, applies the database
migrations, then starts the API (hot reload), the Celery worker and the Vite dev server.

**Embeddings.** `EMBEDDING_PROVIDER=gemini` is fast and needs no local model (the
Gemini free tier allows 1,000 embedding requests a day, enough for a demo with a few
documents). `EMBEDDING_PROVIDER=local` runs bge-m3 on your machine for free, with no
limits, but it downloads ~2.3 GB and is slow without a GPU. Changing the provider means
reprocessing every document, because the two kinds of vectors can't be compared.

**Demo data.**

```bash
docker compose run --rm api python -m app.cli seed
```

Creates `demo@example.com` with a "Demo workspace" holding three sample
notes (cell biology, Newton's laws, the French Revolution). The password is
`SEED_DEMO_PASSWORD` from `.env`, or a random one printed once. Safe to run again.

## How a question is answered

```
question ─► rewrite follow-ups using the chat ─► route
   │
   ├─► dense search   (pgvector cosine, HNSW)  ─┐
   └─► keyword search (Postgres ts_rank_cd)    ─┴─► Reciprocal Rank Fusion ─► top 30
                                                       │
                       cross-encoder re-rank (optional) ◄┘ ─► confidence gate
                                                       │
   below gate ─► "I couldn't find this in your documents" + suggested questions
   above gate ─► best passages ─► their parent sections as numbered sources
                 ─► LLM streams a direct answer, then details, with [n] citations
                 ─► citations mapped to document / page / highlight boxes
                 ─► judge scores groundedness, flags unsupported sentences
```

## API overview

All routes are under `/api/v1` and documented in Swagger.

| Area | Endpoints |
| --- | --- |
| Auth | register, login, refresh, logout, password reset, `GET/PATCH /auth/me` |
| Workspaces | `/workspaces`, members and roles, invitations |
| Documents | upload, URL import, list, file download, reprocess, delete, live events (SSE) |
| Chat | threads, `POST .../ask` (SSE stream), retrieval-only search, feedback, Markdown export |
| Insights | `GET .../documents/{id}/insights`, `POST .../insights/{kind}` |
| Practice tests | `POST/GET /workspaces/{id}/practice-tests`, `GET/DELETE .../{test}`, `POST .../{test}/attempts`, `GET .../attempts/{attempt}` |
| Progress | `GET /workspaces/{id}/progress`, `GET/PUT .../documents/{id}/flashcard-reviews` |
| Notes | `/workspaces/{id}/notes` |
| Voice | `POST /voice/transcribe` |

## Tests and CI

277 backend tests (218 unit, 59 integration) and 36 frontend tests. They use fake AI models, so no
API key is needed.

| Suite | Covers |
| --- | --- |
| Backend unit | chunking, parsers, fusion, citations, groundedness, router, prompts, embedding clients and rate-limit handling, practice-test helpers, security, config |
| Backend integration | the HTTP API end to end against real Postgres + pgvector and the real migrations: auth, ingestion, chat, query routes, insights, practice tests and progress, collaboration, seed; with fake models |
| Frontend (Vitest + Testing Library) | API client and SSE parsing, citations, uploads, charts, practice and progress helpers |

```bash
docker compose run --rm api pytest
docker compose run --rm api ruff check app
docker compose run --rm api mypy app
docker compose run --rm --no-deps frontend sh -c "npm run typecheck && npm run lint && npm test && npm run build"
```

Integration tests use `TEST_DATABASE_URL` when set, otherwise a throwaway
`pgvector/pgvector:pg16` container through testcontainers.

**GitHub Actions** (`.github/workflows/ci.yml`) runs on every push: ruff, mypy (strict),
pytest with coverage (fails under 80 %), the frontend typecheck, ESLint (zero
warnings), Vitest and the production build, then builds both Docker images.

## Deployment

`docker-compose.prod.yml` runs the whole stack on one server: nginx serves the built
frontend and proxies `/api` (buffering off for SSE), only nginx is published, every
service has a health check and memory limit, and migrations run before the API starts.

```bash
cp .env.production.example .env.production       # fill in every empty value
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
```

With hosted embeddings and the re-ranker and Whisper turned off, 2 vCPU / 4 GB RAM is
enough. Put a TLS proxy (for example Caddy) in front: production cookies are
https-only. The images also run on managed platforms: any Postgres 16 with `vector`,
a managed Redis, and `STORAGE_BACKEND=s3` for shared files.

## Configuration

Every setting is an environment variable documented in [.env.example](.env.example)
and [.env.production.example](.env.production.example); settings are validated at
start-up. The main ones:

| Variable | Purpose |
| --- | --- |
| `JWT_SECRET_KEY` | signs access tokens (≥ 32 random characters) |
| `GEMINI_API_KEY`, `OPENAI_API_KEY`, `LLM_PROVIDERS` | answer models and their fallback order |
| `EMBEDDING_PROVIDER` | `gemini`, `openai` or `local` (bge-m3) |
| `RERANKER_ENABLED`, `SPEECH_ENABLED` | the optional local models |
| `STORAGE_BACKEND`, `S3_*` | where uploaded files live |
| `COOKIE_SECURE`, `CORS_ORIGINS`, `FRONTEND_URL` | browser security and links |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` | outgoing email for invitations and password resets; without it, invitations show a link to copy |
| `RATE_LIMIT_*`, `MAX_UPLOAD_MB` | limits |

## Project layout

```
backend/app/
  api/            HTTP only: routers, dependencies, cookies
  core/           config, security, logging, errors, middleware
  db/             models, session, Alembic migrations
  repositories/   queries
  schemas/        Pydantic request/response models
  services/       business logic: ingestion, embeddings, retrieval, router,
                  generation (prompts, citations, judge), llm_providers, insights,
                  study (practice tests and progress)
  workers/        Celery app and tasks
  seed/           sample documents
  tests/          unit/ and integration/
frontend/src/
  api/            typed client, endpoints, SSE
  components/     UI kit, charts, app shell
  features/       one folder per page: chat, documents, insights, practice, progress, ...
  pages/          landing and auth
```

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Documents stay "Queued" | the worker isn't running: `docker compose logs -f worker` |
| Uploads are slow | `EMBEDDING_PROVIDER=local` on a CPU is slow; use `gemini`, then reprocess the documents |
| Questions or uploads fail with a quota error | the Gemini free tier's daily limit is used up; wait for the reset, enable billing, or switch to `local` |
| `503` "Answers need a language model" | set `GEMINI_API_KEY` or `OPENAI_API_KEY`, then `docker compose up -d api worker` |
| Invitation emails don't arrive | check the `SMTP_*` values (Gmail needs an App Password) and run `docker compose logs api`; the page also shows the link to copy |
| Sign-in works locally but not on a server | the site must be https; check `FRONTEND_URL` and `CORS_ORIGINS` |

## Known limitations

- The free Gemini tier limits requests per minute and per day, so many questions in
  quick succession can fail until the limit resets.
- With the re-ranker on, answers took roughly 7 to 30 seconds on a laptop without a GPU.
  Setting `RERANKER_ENABLED=false` skips that step.
- OCR for scanned pages is set up for English, Hindi, Telugu and Kannada. Other
  languages need their Tesseract pack in the backend image and in `OCR_LANGUAGES`.
- The "not found" message is always in English.
