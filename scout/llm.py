"""The only module that talks to a model. Tests replace it with a fake."""
from typing import TypeVar

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from .config import Settings

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """Both the main and the fallback model failed."""


class GeminiLLM:
    """Gemini with client-side rate limiting, retries and a fallback model.

    Temperature is left unset on purpose: Gemini 3+ expects its default, and
    repeatability comes from doing the arithmetic in code.
    """

    def __init__(self, settings: Settings):
        from langchain_google_genai import ChatGoogleGenerativeAI

        limiter = InMemoryRateLimiter(requests_per_second=settings.llm_rpm / 60, max_bucket_size=3)
        self._models = [
            ChatGoogleGenerativeAI(
                model=name,
                api_key=settings.google_api_key,
                rate_limiter=limiter,
                max_retries=2,
                timeout=90,
            )
            for name in (settings.model, settings.fallback_model)
        ]

    def structured(self, schema: type[T], system: str, user: str) -> T:
        """Return an instance of `schema`, never free text."""

        def require(result):
            if result is None:  # malformed or empty output
                raise ValueError(f"model returned no valid {schema.__name__}")
            return result

        chains = [
            (m.with_structured_output(schema, method="json_schema") | require).with_retry(
                retry_if_exception_type=(ValueError,), stop_after_attempt=2
            )
            for m in self._models
        ]
        return self._invoke(chains[0].with_fallbacks(chains[1:]), system, user)

    def with_tools(self, tools: list[BaseTool], system: str, user: str) -> AIMessage:
        """Let the model decide which tool calls to make."""
        chains = [m.bind_tools(tools) for m in self._models]
        return self._invoke(chains[0].with_fallbacks(chains[1:]), system, user)

    @staticmethod
    def _invoke(chain, system: str, user: str):
        try:
            return chain.invoke([SystemMessage(system), HumanMessage(user)])
        except Exception as exc:  # any provider error becomes one type for the nodes
            raise LLMError(f"{type(exc).__name__}: {str(exc)[:300]}") from exc
