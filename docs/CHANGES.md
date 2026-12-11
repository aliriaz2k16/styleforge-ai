# StyleForge AI – v1.1 changes

The backend was aligned with the StyleForge AI proposal and with the coding style of the
Triage Agent reference project. **The Streamlit UI (`frontend/`) was not changed.** Every
endpoint, field and status value the UI uses works exactly as before.

## Proposal gaps closed

| Proposal item | Before | Now |
|---|---|---|
| 6.1 Registration agent "validates required product registration fields" | Not checked | `rules/product_rules.py` + `product.required_fields` in `rules.yaml`; the agent warns about missing fields |
| 7 Google Sheets "importing existing BOM and routing data" | Helper for BOM only, no endpoint | `POST /products/{id}/bom/import-sheets` and `/routing/import-sheets` |
| 7 Google Drive "storing and retrieving … tech packs … and generated reports for document processing" | Upload and list only | `GET /reports/drive/files/{id}/extract`, `POST /agent/run-from-drive`, `POST /reports/products/{id}/export-drive`; the agent saves the report to Drive when asked ("save the report to Drive") |
| 6 Orchestration "handles exceptions" | Errors could return HTTP 500 | `StyleForgeService` degrades gracefully: status `error` with a clear message |
| 4 "Logging, tracing and error handling" | Text logs only | Optional JSON logs, request ids, per-agent latency, LangSmith run names/tags/metadata, credential redaction |
| 8 PostgreSQL | Data only; pending approvals lost on restart | `PostgresSaver` checkpointer is used automatically with PostgreSQL |

## Triage-reference patterns adopted

| Pattern (Triage Agent) | StyleForge file |
|---|---|
| `TriageService` single entry point with `Outcome` enum | `app/agents/service.py` (`StyleForgeService`, `Outcome`) |
| `build_graph(llm, checkpointer)` dependency injection | `app/agents/graph.py`, `make_supervisor(llm)`, `make_workers(llm)` |
| `create_app(service=None)` factory + lifespan builds the service once | `app/main.py` |
| `api/dependencies.py` (`get_service`, `require_api_key`) | `app/api/dependencies.py` |
| `guardrails/input_guard.py`, `guardrails/output_redaction.py` | `app/guardrails/` |
| Settings for timeouts, retries, recursion limit, input size | `app/config.py` |
| JSON logging formatter with structured `extra=` fields | `app/logging_config.py` (`LOG_FORMAT=json`) |
| `run_in_threadpool` around blocking graph calls | `app/api/agent.py`, `app/api/approvals.py` |
| `tests/fakes.py` FakeLLM + `conftest.py`, offline tests | `backend/tests/` (53 tests, $0) |
| Non-root Docker user + `HEALTHCHECK` + `.dockerignore` | `backend/Dockerfile`, `backend/.dockerignore` |

## Behaviour fixes

- **Keyword fallback:** "Validate … and give me a report" now validates (it used to plan only a report when the LLM was down).
- **Lost approval threads:** if the paused graph is gone (MemorySaver after a restart), `/approvals/{id}/decide` still records the human decision instead of failing with 500.
- **Concurrent decide:** a second decision on the same approval returns 409.
- **Missing LLM key:** the API now starts without a key (`LazyLLM`), so CRUD, rules and reports work; agent runs report "OPENAI_API_KEY is not set" as a clean error.
- **Corrupt uploads:** a broken PDF returns HTTP 400, not 500.
- **Drive upload:** the temporary file is deleted after upload.

## LLM provider: OpenAI

Gemini and Groq were replaced by **OpenAI** (`langchain-openai`, `ChatOpenAI`). Settings:
`OPENAI_API_KEY`, `OPENAI_MODEL` (default `gpt-4o-mini`) and optional `OPENAI_BASE_URL`.
`GOOGLE_API_KEY`, `GROQ_API_KEY`, `GEMINI_MODEL`, `GROQ_MODEL` and `LLM_PROVIDER` are no longer used.
Note: proposal section 8 lists "Gemini or Groq"; mention the switch to OpenAI in your report.

## New settings (`.env`)

`LOG_FORMAT`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`, `GRAPH_RECURSION_LIMIT`, `CHECKPOINTER`,
`MAX_INPUT_CHARS`, `MAX_DOCUMENT_CHARS`, `SERVICE_API_KEY`. All have safe defaults.

> `SERVICE_API_KEY` protects `/agent/*` and `/approvals/*`. The Streamlit UI does not send the
> `X-API-Key` header, so keep it **empty** when you use the UI.

## Module moves

`run_workflow()`, `resume_workflow()` and the module-level `graph` were removed from
`agents/graph.py`. Use `StyleForgeService.run()` / `.resume()` instead
(`request.app.state.styleforge_service` inside the API).
