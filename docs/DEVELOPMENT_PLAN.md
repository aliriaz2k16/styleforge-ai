# StyleForge AI – Day-by-Day Development Plan

**Duration:** 30 working days (6 weeks × 5 days), about 4–6 hours per day.
**How to use this plan:** Each day has a **goal**, the **tasks**, the **files** you touch, and a **"Done when"** check. Don't start the next day until that check passes. Commit to GitHub at the end of every day (`git commit -m "Day N: ..."`).

The starter code in this repo already contains a working version of every file. You can work in either of two ways:
- **Learn-by-building (recommended):** for each day, read the file, delete the bodies of its functions, rewrite them yourself, and compare with the original.
- **Fast track:** use the code as is and spend each day understanding it, testing it and extending it.

---

## Phase overview

| Week | Phase | Main result |
|---|---|---|
| 1 | Foundations: setup, database, FastAPI CRUD | A product/BOM/routing API you can test in Swagger |
| 2 | Business rules and Streamlit | Validation engine with tests, plus a usable UI without AI |
| 3 | LangChain agents | LLM extracts product, BOM and routing from text and tech packs |
| 4 | LangGraph orchestration and human-in-the-loop | Supervisor, full graph, approval pause/resume |
| 5 | Integrations, observability, Docker | Google Sheets and Drive, LangSmith, docker compose |
| 6 | Hardening, documentation, demo | Tests, README, Docker Hub, demo video, presentation |

---

## WEEK 1 – Foundations

### Day 1 – Environment and project skeleton
**Goal:** Your machine is ready and the repo runs.
- Install Python 3.12, Git, VS Code (Python + Pylance extensions), Docker Desktop.
- Create a GitHub repo `styleforge-ai`, copy this project in, and make the first commit.
- Create a virtual env: `python -m venv .venv` → activate it → `pip install -r backend/requirements.txt -r frontend/requirements.txt`.
- `cp .env.example .env` (leave the LLM keys empty for now).
- Get an OpenAI API key (platform.openai.com → API keys) and add a few dollars of credit.
- Read: `README.md`, then the folder structure.
- **Files:** `.env`, `.gitignore`, `requirements.txt`
- **Done when:** `cd backend && pytest -v` shows the rule tests passing.

### Day 2 – Configuration and database
**Goal:** Understand settings and the database connection.
- Study `app/config.py`: how `.env` values become typed settings.
- Study `app/database.py`: engine, `SessionLocal`, `get_db()` dependency.
- Learn the SQLAlchemy 2.0 basics: `Mapped`, `mapped_column`, `relationship`.
- **Files:** `config.py`, `database.py`
- **Done when:** in a Python shell, `from app.database import init_db; init_db()` creates `styleforge.db`.

### Day 3 – Data model (domain design)
**Goal:** Tables for Product, BOMItem, RoutingOperation, ValidationIssue, ApprovalRequest, AuditLog.
- Draw the ER diagram on paper (Product 1→many BOM/Routing/Issues/Approvals).
- Study `app/models.py`. Decide whether you need extra fields for your company (e.g. `fit`, `wash_type`).
- Understand the status lifecycle: DRAFT → BOM_READY → ROUTING_READY → VALIDATED → PENDING_APPROVAL → APPROVED/REJECTED.
- **Files:** `models.py`
- **Done when:** you can open `styleforge.db` in DB Browser for SQLite and see all 6 tables.

### Day 4 – Pydantic schemas
**Goal:** API contracts and LLM output contracts.
- Study `app/schemas.py`: `XxxCreate` vs `XxxRead`, `from_attributes=True`.
- Note how the `Field(description=...)` text will later be sent to the LLM.
- **Stretch:** add Alembic (`pip install alembic`, `alembic init migrations`) for schema migrations.
- **Files:** `schemas.py`
- **Done when:** `ProductCreate(style_code="X", style_name="Y")` validates and a wrong type raises an error.

### Day 5 – FastAPI CRUD and service layer
**Goal:** A working REST API without any AI.
- Study `app/services/product_service.py` (why a service layer: the API and the agents share it).
- Study `app/api/products.py` and `app/main.py`.
- Run `uvicorn app.main:app --reload` from `backend/` → open `http://localhost:8000/docs`.
- In Swagger: create a product, PUT a BOM, PUT a routing, GET them back.
- **Files:** `product_service.py`, `api/products.py`, `main.py`
- **Done when:** you can create the product TS-1001 with a 5-line BOM entirely through Swagger.

---

## WEEK 2 – Business rules and UI

### Day 6 – Configurable rules (YAML)
**Goal:** Rules a merchandiser can edit without touching code.
- Study `rules/rules.yaml` and `rules/rule_config.py`.
- Talk to a real product development/IE person (or use your experience): adjust the required trims, UOMs and SAM targets.
- **Done when:** changing `max_wastage_pct` changes the validation output after a restart.

### Day 7 – BOM validation engine
**Goal:** Deterministic BOM checks.
- Study `rules/bom_rules.py`. Understand the "small function + registry list" pattern.
- **Add one new rule yourself**, e.g. "every colorway must have a matching fabric color", or "a polo must have buttons".
- **Done when:** your new rule has a passing test in `tests/test_rules.py`.

### Day 8 – Routing validation engine
**Goal:** Deterministic routing checks.
- Study `rules/routing_rules.py`: department order, duplicate sequences, SAM ranges, total SAM target.
- **Add one rule**, e.g. "a hoodie must have a hood attach operation", or "the first operation must be CUTTING".
- Wire up `POST /products/{id}/validate` and try it in Swagger.
- **Done when:** `pytest -v` passes and the seeded broken product (Day 10) shows errors.

### Day 9 – Streamlit UI, part 1
**Goal:** Dashboard and Products pages.
- Study `frontend/streamlit_app.py`: the `api()` helper, `product_picker`, and `st.data_editor` grids.
- Run `streamlit run streamlit_app.py` from `frontend/`.
- **Done when:** you can create a product, edit its BOM/routing in the grid, save, and validate from the UI.

### Day 10 – Streamlit UI, part 2 + demo data
**Goal:** Reports and Activity Log pages; seed data.
- Run `python scripts/seed_demo.py` → TS-2001 (valid) and PL-3001 (broken).
- Check the Reports page (SAM by department chart) and the Activity Log.
- **Weekly review:** commit, and write 5 lines in `docs/progress.md` about what you learned.
- **Done when:** a complete manual (non-AI) workflow works end to end.

---

## WEEK 3 – LangChain agents

### Day 11 – LLM basics with LangChain
**Goal:** Talk to OpenAI from Python.
- Put your key in `.env`. Study `agents/llm.py`.
- In a Python shell: `from app.agents.llm import get_llm; print(get_llm().invoke("Name 3 sewing machine types").content)`.
- Learn `with_structured_output()`: ask for a `ProductCreate` from a sentence.
- **Done when:** structured extraction returns a valid Pydantic object.

### Day 12 – Prompts and Product Registration Agent
**Goal:** Text → product row.
- Study `agents/prompts.py` and `registration_node` in `agents/workers.py`.
- Test the prompt alone on `data/sample_tech_pack_TS1001.txt`. Tune the prompt until the style code, sizes and colors are correct.
- **Done when:** the extracted product matches the tech pack 100%.

### Day 13 – Document processing (PyMuPDF + OCR)
**Goal:** PDF/image tech packs → text.
- Install Tesseract locally (Windows installer / `apt install tesseract-ocr`).
- Study `documents/extractor.py`. Convert the sample TXT to PDF (print to PDF) and also take a phone photo of it.
- Test `POST /reports/documents/extract` in Swagger with both files.
- **Done when:** both the PDF and the photo give readable text.

### Day 14 – Bill of Material Agent
**Goal:** Text → BOM lines.
- Study `bom_node`. Run it on the sample: all 10 BOM lines are expected.
- Common fixes: category mistakes (tape = TRIM), and units ("pcs" → "PCS"; normalise with `.upper()` in the service).
- **Done when:** the extracted BOM passes BOM validation with no ERRORs.

### Day 15 – Product Routing Agent
**Goal:** Text → routing; AI draft when no routing is given.
- Study `routing_node` (extraction + `ROUTING_DRAFT_PROMPT` fallback).
- Test with the sample, and with a product that has no routing text (check that the AI draft is sensible).
- **Done when:** the extracted routing passes routing validation; the draft is labelled "AI-proposed DRAFT".

---

## WEEK 4 – LangGraph orchestration

### Day 16 – LangGraph fundamentals
**Goal:** Understand State, nodes, edges and reducers.
- Read the LangGraph quickstart docs. Build a 2-node toy graph in a scratch file.
- Study `agents/state.py`: why `messages` uses `operator.add`.
- **Done when:** you can explain "a node returns only the keys it changed".

### Day 17 – Supervisor agent and graph wiring
**Goal:** Plan-driven routing.
- Study `agents/supervisor.py` (`RoutePlan`, `_fix_plan`, `route_next`) and `agents/graph.py`.
- Call `GET /agent/graph`, paste the Mermaid text into mermaid.live, and save the image for your report.
- Try `POST /agent/run` with: "Validate product 1 and give me a report" and `product_id=1`.
- **Done when:** the messages show the correct plan and each agent's output.

### Day 18 – Validation and Reporting agents in the graph
**Goal:** Full pipeline without approval.
- Run "Create a product with BOM and routing from this tech pack" using `/agent/run-with-file` and the sample.
- Study `bom_validation_node`, `routing_validation_node` and `reporting_node` (the AI summary).
- **Done when:** one request creates the product, BOM and routing, validates them, and returns a report.

### Day 19 – Human-in-the-loop approval
**Goal:** Pause → human decides → resume.
- Study `agents/approval.py` (`interrupt()` and why it is idempotent) and `api/approvals.py` (`Command(resume=...)`).
- Test: run the full pipeline → status `waiting_for_approval` → approve in Streamlit → the report is generated.
- Test rejection too, and check that the product status becomes REJECTED.
- **Stretch:** replace `MemorySaver` with `PostgresSaver` (`langgraph-checkpoint-postgres`) so approvals survive restarts.
- **Done when:** approve and reject both work from the Approvals page.

### Day 20 – Error handling and guardrails
**Goal:** The graph never crashes the API.
- Test failure cases: a wrong API key, an empty message, a garbage PDF, a product id that does not exist.
- Check that `agent_node` turns exceptions into `error` + message, and that `route_next` stops.
- Check that the supervisor keyword fallback works when the LLM is down.
- **Done when:** every failure case shows a clear message in the UI, not a stack trace.

---

## WEEK 5 – Integrations, observability, Docker

### Day 21 – Google Cloud setup
**Goal:** Service account ready.
- Follow the steps at the top of `integrations/google_auth.py`.
- Create a Google Sheet "StyleForge Reports" and a Drive folder "Tech Packs"; share both with the service account email.
- Put the IDs in `.env`.
- **Done when:** `from app.integrations.google_drive import list_tech_packs; list_tech_packs()` returns `[]` without an error.

### Day 22 – Google Sheets API (External API #1)
**Goal:** Export reports; import a BOM.
- Study `integrations/google_sheets.py`. Use the "Export to Google Sheets" button on the Reports page.
- Ask the agent: "Generate a report and export it to Google Sheets".
- **Stretch:** add an endpoint and a UI button for `import_bom_from_sheet`.
- **Done when:** a tab named after the style code appears with the BOM, routing and issues.

### Day 23 – Google Drive API (External API #2)
**Goal:** Store and reuse tech packs.
- Test `POST /reports/drive/upload` and `GET /reports/drive/files`.
- **Stretch:** in Streamlit, add "Pick tech pack from Drive" → `download_file` → `extract_text` → run the agents.
- **Done when:** the uploaded sample appears in the Drive folder.

### Day 24 – Observability: logging and LangSmith
**Goal:** See inside the agents.
- Create a LangSmith account; set `LANGSMITH_TRACING=true` and the API key in `.env`.
- Run the full pipeline, then open the LangSmith trace: the supervisor plan, each LLM call, latency and tokens.
- Check the backend logs (`logging_config.py` format and the request timing middleware).
- Take screenshots for your report.
- **Done when:** one trace shows every node of the graph.

### Day 25 – Docker
**Goal:** The whole system runs in containers.
- Study both `Dockerfile`s and `docker-compose.yml` (healthcheck, service names, volumes).
- `docker compose up --build` → UI on :8501, API on :8000 with PostgreSQL.
- Run `seed_demo.py` against the container API.
- **Done when:** the full AI workflow plus approval works inside Docker with PostgreSQL.

---

## WEEK 6 – Hardening and delivery

### Day 26 – Testing
**Goal:** Confidence before the demo.
- Run `pytest -v` (rules, supervisor plan, API smoke test).
- Add tests: a BOM with duplicate lines, rejection flow status, and `extract_text` on the sample TXT.
- Create 3 more synthetic tech packs (hoodie, polo, trouser) and run them through the agents; note the accuracy in a table.
- **Done when:** all tests are green, and you have an accuracy table for your report.

### Day 27 – Prompt tuning and UX polish
**Goal:** Better extraction, nicer UI.
- Fix the extraction mistakes found on Day 26 (prompt wording, few-shot examples).
- UI: show validation errors in red and warnings in amber; add a product status filter.
- **Done when:** all 4 sample tech packs extract with no ERROR-level validation issues.

### Day 28 – Documentation
**Goal:** Someone else can run your project.
- Update `README.md`: architecture diagram (Mermaid from Day 17), setup, environment variables, screenshots.
- Write `docs/architecture.md`: the agents, the graph, the data model, and the design decisions ("LLM extracts, rules validate"; "service layer"; "idempotent approval").
- **Done when:** a friend can run the project from the README alone.

### Day 29 – Docker Hub and deployment
**Goal:** Published images and a live demo option.
- `docker login` → tag and push: `docker tag styleforge-ai-backend <user>/styleforge-backend:1.0` → `docker push ...` (the same for the frontend).
- Optional live deploy: Render or Railway (backend + Postgres) and Streamlit Community Cloud (frontend, `API_URL` set to the backend URL).
- **Done when:** the images are on Docker Hub and the deployment instructions are in the README.

### Day 30 – Demo video and presentation
**Goal:** Final deliverables.
- Demo script (5–7 min): problem → architecture → upload tech pack → agents run → validation errors → fix in the grid → re-validate → approval → report → Google Sheets → LangSmith trace.
- Record with OBS; make 10–12 slides that follow the proposal sections.
- **Done when:** every item in proposal section 10 (Project Deliverables) is ticked.

---

## Deliverables checklist (from the proposal)

- [ ] Functional Streamlit user interface
- [ ] FastAPI backend
- [ ] LangGraph multi-agent architecture
- [ ] At least two external API integrations (Google Sheets and Google Drive)
- [ ] PostgreSQL database
- [ ] Logging and tracing implementation
- [ ] GitHub repository with documentation
- [ ] Dockerized application
- [ ] Docker Hub image
- [ ] Live application or Docker deployment instructions
- [ ] Demonstration video

## If you fall behind

Protect the core: Days 5, 7–8, 12–14, 17–19 and 25. These can be cut or shortened: Drive integration (Day 23 → upload only), the Day 15 AI draft, Day 27 UI polish, and live deployment (Day 29 → Docker instructions only).
