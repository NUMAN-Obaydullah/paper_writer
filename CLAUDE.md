# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

An automated CS review-paper generator. Given a title/keywords, it fetches recent papers from Semantic Scholar, parses PDFs with Nougat (OCR → Markdown), embeds chunks into pgvector, then drives a CrewAI multi-agent pipeline (researcher → synthesizer → writer → critique) over a local Ollama LLM to draft each section. Progress streams live to a TipTap editor over WebSockets, and the result exports as an Overleaf-ready ZIP (IEEEtran `main.tex` + `references.bib` + figures).

## Commands

```bash
# Full stack (Postgres+pgvector, Redis, Daphne web, Celery worker)
docker-compose up

# Local development (requires Postgres w/ pgvector on :5432 and Redis on :6379)
pip install -r requirements.txt
python manage.py migrate
daphne -b 0.0.0.0 -p 8000 paper_writer.asgi:application   # NOT runserver — WebSockets need ASGI
celery -A paper_writer worker -l info --concurrency=1     # concurrency=1 is intentional (GPU VRAM)

# Frontend (TipTap editor bundle)
npm install
npm run dev      # vite dev server
npm run build    # bundles generator_gui/static/js/interactive_editor.js → generator_gui/static/dist/editor.bundle.js

# Tests (generator_gui/tests.py covers services/citations.py — SimpleTestCase, no DB rows needed)
python manage.py test generator_gui
```

External runtime dependencies not in requirements.txt: an **Ollama** server running `llama3` on its default port (used by CrewAI agents), **poppler** (for pdf2image), and **graphviz** binaries (for PRISMA flowcharts).

## Architecture

Two Django packages: `paper_writer/` (project config: settings, ASGI/Channels routing, Celery app) and `generator_gui/` (the single app holding everything else).

### End-to-end pipeline

1. **`POST /generate`** (`generator_gui/views.py`) — creates a `ReviewProject`, synchronously fetches ~30 papers via `services/data_ingestion.py` (Semantic Scholar API, enriched with PapersWithCode), creates seven fixed `PaperSection` stubs, then queues a **Celery chord**: all `ingest_paper_task`s must finish before `start_drafting_pipeline_task` fires.
2. **Ingestion** (`tasks.py::ingest_paper_task` → `services/ingestion_orchestrator.py`) — download PDF → Nougat parse to Markdown (`services/nougat_parser.py`, GPU/bf16) → split by Markdown headers (`services/rag_search.py::chunk_paper_markdown`) → embed each chunk with sentence-transformers `all-mpnet-base-v2` (768-d, `services/embeddings.py`) → save `PaperChunk` rows to pgvector.
3. **Drafting** (`tasks.py::draft_section_task`) — one Celery task per section builds a CrewAI crew via `services/agent_orchestrator.py::create_section_workflow`. Four sequential agents (researcher → synthesizer → writer → critique); the researcher has two tools: `fetch_vector_chunks` (RAG over pgvector via `CosineDistance`) and `check_papers_with_code`. The critique agent can delegate back to the writer.
4. **Live updates** — Celery tasks push progress to the browser via Channels: `channel_layer.group_send` to group `editor_{project_id}` → `consumers.py::EditorConsumer` → WebSocket `ws/editor/<project_id>/` → TipTap editor (`static/js/interactive_editor.js`).
5. **Export** (`POST /api/projects/<id>/export/` → `services/exporter.py`) — resolves inline citations, assembles sections into an IEEEtran LaTeX document, generates BibTeX from scraped metadata, zips with figures into `media/exports/`.

### Citation grounding (`services/citations.py`)

Cite keys are generated in **one place** — `citations.py::build_cite_key` — and every layer must agree on them or citations silently break:

- `rag_search.py::search_paper_chunks` prints a `Cite key:` line with each retrieved chunk, so the agents can only cite papers they actually retrieved.
- The writer agent is instructed (via `citations.CITATION_INSTRUCTION`, injected into its backstory *and* the draft/critique task descriptions) to cite as `[@cite_key]`. Numeric `[1]` citations are fabrications — the critique agent caps the score at 40 when it sees one.
- `views.py::search_citations` returns the same key as each dropdown item's `id`, and `editor_extensions.js::CitationExtension.renderText` serialises the node to `[@id]`.
- `exporter.py::_resolve_section` rewrites `[@key]` → `\cite{key}` against the keys written into `references.bib`. **Unresolvable markers are left verbatim, never deleted**, and reported through `exporter.citation_report` → the export API response → an alert in the UI. Silently dropping them would make an unsourced draft look sourced.

`services/citations.py` deliberately imports nothing from Django so it stays unit-testable.

### Key constraints and gotchas

- **DB is PostgreSQL + pgvector**, not SQLite (the stray `db.sqlite3` file is a leftover). The first migration installs the vector extension; `PaperChunk.embedding` is a 768-d `VectorField` with an HNSW cosine index.
- **Celery worker must stay `--concurrency=1`** — Nougat and the LLM share one 16GB GPU.
- The web process must run under **Daphne/ASGI** (Channels WebSockets); `daphne` is first in `INSTALLED_APPS`.
- Agents and their RAG tool are built **per crew** by `agent_orchestrator.py::_build_agents` / `_build_project_tools`, which close over `project_id`. Do not hoist them back to module level: a module-level `fetch_vector_chunks` has nowhere to carry the project id, which is how every project used to be drafted from project 1's literature.
- The editor rebuilds its document from `GET /api/projects/<id>/` on load (`?project=<id>` in the URL selects one), so a refresh mid-run no longer shows a blank page. `section_complete` patches a single section rather than calling `setContent` on the whole doc; `status` messages go to `#editor-status`, never into the document.
- **User edits in the TipTap editor are still not persisted** — there is no save endpoint, so `export` always serialises `PaperSection.content` as the agents left it. The editor guards against data loss (it stops re-rendering once the user types, queueing new sections behind the "Reload draft" button) but a page refresh discards manual edits.
- External API calls go through `data_ingestion.py::polite_request`, which sleeps 3s per request and retries on 429 — keep using it for Semantic Scholar / PapersWithCode calls.
- The critique agent is expected to return `{'score': int, 'feedback': str, 'approved_text': str}`; `draft_section_task` falls back to `str(result)` if it isn't a dict.
- Vite builds directly into Django's static tree (`generator_gui/static/dist/`); the source entry is `generator_gui/static/js/interactive_editor.js`.
- Redis/Postgres hosts resolve via `DB_HOST`/`REDIS_HOST` env vars (default `localhost`; docker-compose sets them to the service names).
