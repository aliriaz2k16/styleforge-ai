"""
=====================================================================
SECTION: LANGGRAPH - BUILDING THE GRAPH
=====================================================================
                     ┌──────────────┐
          START ───> │  supervisor  │
                     └──────┬───────┘
                            │ route_next (conditional edge)
     ┌──────────┬───────────┼────────────┬───────────────┬──────────────┐
     ▼          ▼           ▼            ▼               ▼              ▼
 register   build_bom  build_routing  validate_bom  validate_routing  request_approval
     │          │           │            │               │              │ (interrupt)
     └──────────┴───────────┴─── route_next ─────────────┴──────────────┘
                                         │
                                         ▼
                                  generate_report ──> END

Every worker uses the SAME conditional edge (route_next) so the plan list
fully controls the flow. Adding a new agent = write node + add it to
make_workers() + add it to STEP_ORDER in supervisor.py.

build_graph(llm, checkpointer) takes BOTH as arguments (dependency
injection, as in the triage reference). It does not run anything; the
StyleForgeService in service.py owns the compiled graph.

Checkpointer (see build_checkpointer):
  * MemorySaver   - development / tests (pending approvals lost on restart).
  * PostgresSaver - production: paused approvals survive a backend restart.
"""
import logging

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.agents.approval import approval_node
from app.agents.state import StyleForgeState
from app.agents.supervisor import STEP_ORDER, make_supervisor, route_next
from app.agents.workers import make_workers
from app.config import Settings

log = logging.getLogger(__name__)


def build_graph(llm, checkpointer: BaseCheckpointSaver):
    workers = make_workers(llm) | {"request_approval": approval_node}
    assert set(workers) == set(STEP_ORDER), "every plan step needs exactly one node"

    g = StateGraph(StyleForgeState)
    g.add_node("supervisor", make_supervisor(llm))
    for name in STEP_ORDER:
        g.add_node(name, workers[name])

    g.add_edge(START, "supervisor")

    # Possible destinations for the conditional edge (helps graph drawing too).
    destinations = {name: name for name in STEP_ORDER} | {END: END}
    g.add_conditional_edges("supervisor", route_next, destinations)
    for name in STEP_ORDER:
        g.add_conditional_edges(name, route_next, destinations)

    return g.compile(checkpointer=checkpointer)


def _postgres_conninfo(database_url: str) -> str:
    """SQLAlchemy URL -> plain libpq URL ('postgresql+psycopg://' -> 'postgresql://')."""
    scheme, rest = database_url.split("://", 1)
    return "postgresql://" + rest if scheme.startswith("postgres") else database_url


def build_checkpointer(settings: Settings) -> tuple[BaseCheckpointSaver, str]:
    """Return (checkpointer, kind). kind is shown in /health."""
    mode = settings.checkpointer.lower()
    is_pg = settings.database_url.startswith("postgres")
    if mode == "memory" or (mode == "auto" and not is_pg):
        return MemorySaver(), "memory"

    try:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            _postgres_conninfo(settings.database_url),
            max_size=10,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            open=True,
        )
        saver = PostgresSaver(pool)
        saver.setup()                      # creates checkpoint tables once (idempotent)
        return saver, "postgres"
    except Exception as exc:  # noqa: BLE001
        if mode == "postgres":
            raise
        log.warning("PostgresSaver unavailable (%s); falling back to MemorySaver.", type(exc).__name__)
        return MemorySaver(), "memory"
