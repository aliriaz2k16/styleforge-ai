"""
=====================================================================
SECTION: LANGCHAIN - LLM FACTORY (OpenAI)
=====================================================================
build_llm(settings) returns a LangChain ChatOpenAI model configured from
.env (OPENAI_API_KEY, OPENAI_MODEL). Every agent uses the same model
through .invoke() and .with_structured_output(PydanticClass).

with_structured_output() on ChatOpenAI uses OpenAI's native structured
outputs / function calling, so the agents get validated Pydantic objects
(ProductCreate, BOMExtraction, RoutingExtraction, RoutePlan).

LazyLLM
  The real model is created on FIRST USE, not at startup. That means:
    * the API starts (and /health, CRUD, rules all work) even with no key;
    * a missing key becomes a clear agent error message, not a crash;
    * tests pass a fake LLM instead and never touch the network.

Install:  pip install langchain-openai
"""
import threading

from langchain_core.language_models.chat_models import BaseChatModel

from app.config import Settings


def build_llm(settings: Settings) -> BaseChatModel:
    from langchain_openai import ChatOpenAI

    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not set in .env")
    return ChatOpenAI(
        model=settings.openai_model,
        temperature=settings.llm_temperature,
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url or None,
        timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )


class LazyLLM:
    """Proxy that builds the real chat model the first time it is used."""

    def __init__(self, settings: Settings):
        self._settings = settings
        self._llm: BaseChatModel | None = None
        self._lock = threading.Lock()

    def _get(self) -> BaseChatModel:
        if self._llm is None:
            with self._lock:
                if self._llm is None:
                    self._llm = build_llm(self._settings)
        return self._llm

    def invoke(self, *args, **kwargs):
        return self._get().invoke(*args, **kwargs)

    def with_structured_output(self, schema, **kwargs):
        return self._get().with_structured_output(schema, **kwargs)


def get_llm() -> BaseChatModel:
    """Convenience for a Python shell (Day 11):
        from app.agents.llm import get_llm
        print(get_llm().invoke("Name 3 sewing machine types").content)
    """
    from app.config import settings
    return build_llm(settings)


def structured_llm(schema):
    """Shell shortcut: an LLM that MUST answer with JSON matching `schema`.

        product = structured_llm(ProductCreate).invoke("Style TS-1001, men's crew neck tee ...")
    """
    return get_llm().with_structured_output(schema)
