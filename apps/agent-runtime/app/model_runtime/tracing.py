"""Redacted, execution-local callbacks for the governed model boundary."""
from __future__ import annotations
from threading import Lock
from typing import Any
from uuid import UUID, uuid4
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult
from app.tracing import AgentTraceContext, LangfuseAgentTracer, NoOpAgentTracer


class GovernedLangfuseCallback(BaseCallbackHandler):
    # Callback threads can differ; no current-span ContextVar lives across calls.
    run_inline = True

    def __init__(self, tracer: LangfuseAgentTracer | NoOpAgentTracer, *, node_name: str,
                 model: str, prompt_version: str, trusted_context: dict[str, Any]) -> None:
        self._tracer = tracer
        self._node_name = node_name
        self._model = model
        invocation_id = trusted_context.get("agent_invocation_id") or uuid4().hex
        self._context = AgentTraceContext(
            trace_id=invocation_id, request_id=invocation_id,
            case_id=trusted_context.get("case_id") or invocation_id,
            workflow_id=trusted_context.get("agent_session_id") or invocation_id,
            user_id=trusted_context.get("actor_id"), role=trusted_context.get("actor_role", "SYSTEM"),
            prompt_version=prompt_version, tenant_id=trusted_context.get("tenant_id", "default"),
            room_type=trusted_context.get("room_type", "agent"),
            traceparent=trusted_context.get("traceparent"),
        )
        self._lock = Lock()
        self._observations: dict[UUID, Any] = {}

    def on_chat_model_start(self, serialized: Any, messages: Any, *, run_id: UUID, **kwargs: Any) -> None:
        del serialized, kwargs
        observation = self._tracer.start_generation(
            context=self._context, node_name=self._node_name, model=self._model,
            payload=[[message.content for message in batch] for batch in messages],
        )
        with self._lock:
            self._observations[run_id] = observation

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        del kwargs
        with self._lock:
            observation = self._observations.pop(run_id, None)
        if observation is None:
            return
        try:
            first = response.generations[0] if response.generations else []
            message = getattr(first[0], "message", None) if first else None
            metadata = getattr(message, "response_metadata", {}) or {}
            safe_metadata = {
                key: value for key, value in metadata.items()
                if key in {"latency_ms", "transport_attempts", "repairs_used"}
                and type(value) is int and value >= 0
            }
            observation.complete(getattr(message, "content", None), metadata=safe_metadata,
                                 token_usage=metadata.get("token_usage", {}))
        finally:
            observation.end()

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        del kwargs
        with self._lock:
            observation = self._observations.pop(run_id, None)
        if observation is not None:
            observation.fail(error)
            observation.end()
