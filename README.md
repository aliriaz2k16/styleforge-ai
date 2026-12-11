# StyleForge AI

**Agentic AI-Powered Apparel Product Development & Management Automation System**

StyleForge AI is a multi-agent system built with LangGraph and LangChain. It turns apparel tech packs into registered products, Bills of Material (BOMs) and product routings. It then validates them against configurable rules and sends them for human approval before release.

> 📅 **Start here:** [`docs/DEVELOPMENT_PLAN.md`](docs/DEVELOPMENT_PLAN.md), a 30-day, day-by-day build plan.

---

## Architecture

```
┌──────────────┐    HTTP     ┌────────────────────────── FastAPI backend ───────────────────────────┐
│  Streamlit   │ ──────────> │  api/products  api/agent  api/approvals  api/reports                 │
│  frontend    │             │        │            │            │             │                     │
└──────────────┘             │        ▼            ▼            ▼             ▼                     │
                             │  services/product_service.py  (shared business logic + audit log)    │
                             │        │            ▲                                                │
                             │        │     agents/graph.py  (LangGraph)                            │
                             │        │       supervisor → registration → BOM → routing →           │
                             │        │       BOM validation → routing validation →                 │
                             │        │       human approval (interrupt) → reporting                │
                             │        ▼                                                             │
                             │  rules/*.py + rules.yaml   documents/extractor.py (PyMuPDF + OCR)    │
                             └────────┬───────────────────────────────┬─────────────────────────────┘
                                      ▼                               ▼
                                PostgreSQL                 Google Sheets API / Google Drive API
                                                           OpenAI LLM (gpt-4o-mini) · LangSmith tracing  
```

**Key design decisions**
1. **The LLM extracts, rules validate.** The LLM reads messy tech packs. Plain Python rules (`rules/`) do the validation, so results are deterministic and testable.
2. **Service layer.** The API routes and the agents share one set of business functions.
3. **The supervisor plans, code enforces.** The LLM picks the steps, and `_fix_plan()` enforces business order (for example, no approval without validation).
4. **Idempotent human approval.** LangGraph `interrupt()` pauses the graph, and `/approvals/{id}/decide` resumes it. With PostgreSQL, `PostgresSaver` keeps paused approvals across restarts.
5. **One service entry point.** `agents/service.py` (`StyleForgeService`) wraps every run: input guardrail → graph → output redaction, with graceful degradation. The LLM and the checkpointer are injected, so tests use a fake LLM and cost $0.
6. **Guardrails in code.** Prompt-injection phrases and over-long requests are blocked before any LLM call; API keys are redacted from every message and log line.

## Project structure

```
styleforge-ai/
├── backend/
│   ├── app/
│   │   ├── main.py               FastAPI app, middleware, routers
│   │   ├── config.py             settings from .env
│   │   ├── database.py           SQLAlchemy engine/session
│   │   ├── models.py             DB tables
│   │   ├── schemas.py            Pydantic API + LLM output models
│   │   ├── logging_config.py     text/JSON logging (+ redaction) + LangSmith notes
│   │   ├── guardrails/           input guard (injection/length) + output redaction
│   │   ├── api/                  FastAPI routers (products, agent, approvals, reports)
│   │   ├── services/             business logic shared by API + agents
│   │   ├── agents/               LangChain + LangGraph (llm, state, prompts, supervisor,
│   │   │                         workers, approval, graph, service)
│   │   ├── rules/                product, BOM + routing validation rules, rules.yaml
│   │   ├── documents/            PyMuPDF + OCR extraction
│   │   └── integrations/         Google Sheets + Google Drive
│   ├── tests/                    pytest
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/streamlit_app.py     Streamlit UI (+ Dockerfile)
├── data/                         synthetic sample tech pack
├── scripts/seed_demo.py          demo data
├── docs/DEVELOPMENT_PLAN.md      30-day plan
├── docs/StyleForge_AI_Execution_Guide.pdf   what to run, where, in which order
├── docs/CHANGES.md               what changed in v1.1 and why
├── docker-compose.yml
└── .env.example
```

## Quick start (local, no Docker)

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt -r frontend/requirements.txt
cp .env.example .env                                   # add OPENAI_API_KEY

cd backend && uvicorn app.main:app --reload            # terminal 1 → http://localhost:8000/docs
cd frontend && streamlit run streamlit_app.py          # terminal 2 → http://localhost:8501
python scripts/seed_demo.py                            # optional demo data
```

## Quick start (Docker + PostgreSQL)

```bash
cp .env.example .env        # fill in keys
docker compose up --build
```

## Try the agents

In the Streamlit **AI Assistant** page, upload `data/sample_tech_pack_TS1001.txt` with this request:

> Create a new product with BOM and routing from the attached tech pack, validate it and send it for approval.

Then open **Approvals** → Approve. The Reporting Agent runs and the report appears.

## Tests

```bash
cd backend && python -m pytest -v
```

All tests run offline: the agent workflow tests use `tests/fakes.py` (a fake LLM), so no API key is needed and they cost nothing.

## Main API endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/agent/run` | Run the multi-agent workflow from text |
| POST | `/agent/run-with-file` | Same, with a tech pack upload |
| POST | `/agent/run-from-drive` | Same, with a tech pack stored in Google Drive |
| GET | `/approvals` | Pending human approvals |
| POST | `/approvals/{id}/decide` | Approve/reject → resumes the graph |
| CRUD | `/products`, `/products/{id}/bom`, `/products/{id}/routing` | Manual data management |
| POST | `/products/{id}/validate` | Run the rule engines |
| GET | `/reports/products/{id}` | BOM + routing report |
| POST | `/reports/products/{id}/export-sheets` | Google Sheets export |
| POST | `/products/{id}/bom/import-sheets`, `/products/{id}/routing/import-sheets` | Google Sheets import |
| POST/GET | `/reports/drive/upload`, `/reports/drive/files` | Google Drive |
| GET | `/reports/drive/files/{file_id}/extract` | Drive tech pack → text |
| POST | `/reports/products/{id}/export-drive` | Save the report (CSV) to Drive |
| GET | `/health` | Liveness probe (version, LLM provider, checkpointer) |

## Scope

Only synthetic data is used. The system does not release products to production, place purchase orders or connect to a live ERP. Final approval is always a human decision.
