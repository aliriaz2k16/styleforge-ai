"""
=====================================================================
SECTION: STYLEFORGE SERVICE - the single entry point to the agents
=====================================================================
Pipeline for every run:

    input guardrail -> LangGraph (supervisor + agents) -> output redaction

with graceful degradation if anything in the middle fails.

The API routes and the tests all use this class - none of them touch
LangGraph directly (same pattern as TriageService in the reference).

    service = StyleForgeService(settings)                   # production
    service = StyleForgeService(settings, llm=FakeLLM(...))  # tests, $0

Outcome (logged and returned to callers):
    completed             graph reached END
    waiting_for_approval  graph paused at interrupt() for a human
    blocked               input guardrail refused the request (0 LLM calls)
    error                 an agent failed, or the graph itself failed
"""
import logging
import time
import uuid
from enum import Enum

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from app.agents.graph import build_checkpointer, build_graph
from app.agents.llm import LazyLLM
from app.agents.state import StyleForgeState
from app.config import Settings
from app.guardrails.input_guard import InputVerdict, check_input, clean_document
from app.guardrails.output_redaction import redact, redact_all

log = logging.getLogger(__name__)


class Outcome(str, Enum):
    COMPLETED = "completed"
    WAITING = "waiting_for_approval"
    BLOCKED = "blocked"
    ERROR = "error"


class StyleForgeService:
    def __init__(self, settings: Settings, llm=None, checkpointer: BaseCheckpointSaver | None = None):
        self.settings = settings
        if checkpointer is None:
            checkpointer, self.checkpointer_kind = build_checkpointer(settings)
        else:
            name = type(checkpointer).__name__
            self.checkpointer_kind = "postgres" if "Postgres" in name else "memory" if name == "MemorySaver" else name
        self._checkpointer = checkpointer
        # Build the graph ONCE (compiling is relatively expensive).
        self.graph = build_graph(llm or LazyLLM(settings), checkpointer)

    def close(self) -> None:
        """Release the PostgreSQL connection pool (called at API shutdown)."""
        pool = getattr(self._checkpointer, "conn", None)
        if pool is not None and hasattr(pool, "close"):
            pool.close()

    # ------------------------------------------------------------------ config
    def _config(self, thread_id: str, product_id: int | None = None, kind: str = "run") -> dict:
        """Recursion limit + LangSmith run name/tags/metadata in one place."""
        return {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": self.settings.graph_recursion_limit,
            "run_name": f"styleforge_{kind}",
            "tags": ["styleforge", kind, self.settings.llm_provider],
            "metadata": {"thread_id": thread_id, "product_id": product_id},
        }

    # ------------------------------------------------------------------ main entry points
    def run(self, message: str, product_id: int | None = None,
            document_text: str | None = None, thread_id: str | None = None) -> dict:
        thread_id = thread_id or str(uuid.uuid4())
        start = time.perf_counter()
        result = self._run(message, product_id, document_text, thread_id)
        self._log(result, start)
        return result

    def resume(self, thread_id: str, approved: bool, reviewer: str, comment: str | None) -> dict:
        """Second half of interrupt(): continue a paused thread with the human decision."""
        start = time.perf_counter()
        snapshot = self.graph.get_state(self._config(thread_id))
        if not snapshot.next:
            # Thread unknown (e.g. MemorySaver after a restart) or not paused.
            raise LookupError("This workflow is not waiting for approval "
                              "(was the backend restarted while using MemorySaver?).")
        try:
            self.graph.invoke(
                Command(resume={"approved": approved, "reviewer": reviewer, "comment": comment}),
                self._config(thread_id, snapshot.values.get("product_id"), kind="resume"),
            )
            result = self._package(thread_id)
        except Exception as exc:  # noqa: BLE001
            log.exception("resume failed", extra={"thread_id": thread_id})
            result = self._degraded(thread_id, snapshot.values.get("product_id"), exc)
        self._log(result, start)
        return result

    def _run(self, message, product_id, document_text, thread_id) -> dict:
        # 1. Input guardrail - the LLM never sees a blocked request.
        guard = check_input(message, self.settings.max_input_chars)
        if guard.verdict is InputVerdict.BLOCKED:
            return self._response(thread_id, Outcome.BLOCKED, product_id,
                                  [f"[Guardrail] Request blocked: {guard.reason}"])

        initial: StyleForgeState = {
            "user_request": message.strip(),
            "document_text": clean_document(document_text, self.settings.max_document_chars),
            "product_id": product_id,
            "messages": [],
            "issues": [],
            "error": None,
            "report": None,
            "bom_passed": None,
            "routing_passed": None,
        }

        # 2. Run the graph, with graceful degradation.
        try:
            self.graph.invoke(initial, self._config(thread_id, product_id))
            return self._package(thread_id)
        except Exception as exc:  # noqa: BLE001
            log.exception("graph failed", extra={"thread_id": thread_id})
            return self._degraded(thread_id, product_id, exc)

    # ------------------------------------------------------------------ helpers
    def _package(self, thread_id: str) -> dict:
        """Graph snapshot -> API response shape (AgentRunResponse)."""
        snapshot = self.graph.get_state(self._config(thread_id))
        values = snapshot.values or {}
        approval_payload = next((t.interrupts[0].value for t in snapshot.tasks if t.interrupts), None)
        if values.get("error"):
            outcome = Outcome.ERROR
        elif snapshot.next:
            outcome = Outcome.WAITING
        else:
            outcome = Outcome.COMPLETED
        return self._response(thread_id, outcome, values.get("product_id"),
                              values.get("messages", []), approval_payload, values.get("report"))

    def _degraded(self, thread_id: str, product_id: int | None, exc: Exception) -> dict:
        detail = redact(f"{type(exc).__name__}: {exc}")[:300]
        return self._response(thread_id, Outcome.ERROR, product_id,
                              [f"[System] The workflow could not finish: {detail}"])

    @staticmethod
    def _response(thread_id, outcome: Outcome, product_id, messages, approval=None, report=None) -> dict:
        # 3. Output guardrail - scrub anything that could carry a credential.
        status = outcome.value if outcome is not Outcome.BLOCKED else Outcome.ERROR.value
        return {
            "thread_id": thread_id,
            "status": status,                 # UI contract: completed | waiting_for_approval | error
            "outcome": outcome.value,         # finer-grained: also "blocked"
            "product_id": product_id,
            "messages": redact_all(list(messages)),
            "approval_request": approval,
            "report": report,
        }

    @staticmethod
    def _log(result: dict, start: float) -> None:
        log.info("workflow finished", extra={
            "thread_id": result["thread_id"],
            "product_id": result["product_id"],
            "outcome": result["outcome"],
            "latency_ms": round((time.perf_counter() - start) * 1000),
        })

    # ------------------------------------------------------------------ inspection
    def get_thread(self, thread_id: str) -> dict | None:
        snap = self.graph.get_state({"configurable": {"thread_id": thread_id}})
        if not snap.values:
            return None
        return {"values": snap.values, "next": list(snap.next)}

    def mermaid(self) -> str:
        """Mermaid diagram text of the graph - for the README/presentation."""
        return self.graph.get_graph().draw_mermaid()
