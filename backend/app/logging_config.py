"""
=====================================================================
SECTION: OBSERVABILITY - LOGGING (+ LangSmith tracing)
=====================================================================
Application logging:
  * LOG_FORMAT=text  -> time | level | module | message   (easy to read locally)
  * LOG_FORMAT=json  -> one JSON object per line             (Datadog, Loki, CloudWatch)
  * Use `log = logging.getLogger(__name__)` in each file, never print().
  * Both formats pass through redact(), so an API key that appears in an
    exception message or traceback never reaches the log.
  * Pass structured fields with `extra=`; they appear in JSON logs:
        log.info("run finished", extra={"thread_id": tid, "outcome": "completed"})

LangSmith tracing (agent-level traces: every LLM call, prompt, output,
latency and token count) needs NO code - just these env vars:
    LANGSMITH_TRACING=true
    LANGSMITH_API_KEY=lsv2_...
    LANGSMITH_PROJECT=styleforge-ai
LangChain/LangGraph detect them automatically. The service adds a run
name, tags and metadata (thread_id, product_id) so runs are easy to find.
"""
import json
import logging
import sys

from app.config import settings

# Structured fields we copy from `extra=` into JSON log lines.
EXTRA_KEYS = ("request_id", "thread_id", "product_id", "node", "plan", "outcome",
              "status_code", "path", "method", "latency_ms")


class RedactingFormatter(logging.Formatter):
    """Text formatter that scrubs credentials (also inside tracebacks)."""

    def format(self, record: logging.LogRecord) -> str:
        from app.guardrails.output_redaction import redact
        return redact(super().format(record))


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in EXTRA_KEYS:
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)
        from app.guardrails.output_redaction import redact
        return redact(json.dumps(payload, default=str))


def setup_logging(level: str | None = None, fmt: str | None = None) -> None:
    handler = logging.StreamHandler(sys.stdout)          # Docker collects stdout
    if (fmt or settings.log_format).lower() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(RedactingFormatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel((level or settings.log_level).upper())
    # Quiet very chatty libraries.
    for noisy in ("httpx", "httpcore", "urllib3", "googleapiclient.discovery_cache"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
