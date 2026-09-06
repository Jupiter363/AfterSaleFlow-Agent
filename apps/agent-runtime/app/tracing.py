"""Optional, privacy-preserving Langfuse telemetry; never business authority."""
from __future__ import annotations
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import logging
import re
from typing import Any, Iterator, Protocol

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgentTraceContext:
    trace_id: str
    request_id: str
    case_id: str
    workflow_id: str
    user_id: str | None
    role: str
    prompt_version: str
    tenant_id: str = "default"
    room_type: str = "agent"
    traceparent: str | None = None


def redacted_trace_input(prompt: str) -> str:
    digest = sha256(prompt.encode("utf-8")).hexdigest()
    return f"[REDACTED_INPUT sha256={digest} length={len(prompt)}]"


def redacted_payload(value: Any) -> dict[str, Any]:
    """No raw text, multimodal data, arbitrary keys or reasoning leaves here."""
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return {"redacted": True, "sha256": sha256(encoded).hexdigest(), "bytes": len(encoded)}


def correlation_hash(tenant: str, value: str) -> str:
    return sha256(json.dumps([tenant, value], ensure_ascii=False).encode("utf-8")).hexdigest()


class WorkflowTrace(Protocol):
    def complete(self, output: dict[str, Any]) -> None: ...


class AgentTracer(Protocol):
    @contextmanager
    def workflow(self, context: AgentTraceContext, payload: dict[str, Any]) -> Iterator[WorkflowTrace]: ...

    def generation(self, context: AgentTraceContext, node_name: str, model: str,
                   prompt: str, output: dict[str, Any], latency_ms: int,
                   token_usage: dict[str, int]) -> None: ...


class _Observation:
    """Exporter errors cannot mask business errors, cancellation, or results."""
    def __init__(self, observation: Any) -> None:
        self.observation = observation

    def complete(self, output: Any, *, metadata: dict[str, Any] | None = None,
                 token_usage: dict[str, int] | None = None) -> None:
        if self.observation is None:
            return
        try:
            fields: dict[str, Any] = {"output": redacted_payload(output)}
            if metadata is not None:
                fields["metadata"] = {
                    key: value for key, value in metadata.items()
                    if key in {"latency_ms", "transport_attempts", "repairs_used"}
                    and type(value) is int and value >= 0
                }
            if isinstance(token_usage, dict):
                fields["usage_details"] = {
                    key: value for key, value in token_usage.items()
                    if key in {"input", "output", "total"} and type(value) is int and value >= 0
                }
            self.observation.update(**fields)
        except Exception:
            LOGGER.warning("LANGFUSE_OBSERVATION_UPDATE_FAILED")

    def fail(self, error: BaseException) -> None:
        if self.observation is not None:
            try:
                # Error messages/stack traces can contain prompts or credentials.
                self.observation.update(level="ERROR", status_message=type(error).__name__)
            except Exception:
                LOGGER.warning("LANGFUSE_OBSERVATION_UPDATE_FAILED")

    def end(self) -> None:
        if self.observation is not None:
            try:
                self.observation.end()
            except Exception:
                LOGGER.warning("LANGFUSE_OBSERVATION_END_FAILED")


class NoOpAgentTracer:
    @contextmanager
    def workflow(self, context: AgentTraceContext, payload: dict[str, Any]) -> Iterator[WorkflowTrace]:
        yield _Observation(None)

    def generation(self, context: AgentTraceContext, node_name: str, model: str,
                   prompt: str, output: dict[str, Any], latency_ms: int,
                   token_usage: dict[str, int]) -> None:
        pass

    def start_generation(self, **kwargs: Any) -> _Observation:
        return _Observation(None)

    def flush(self) -> None:
        pass

    def shutdown(self) -> None:
        pass


class LangfuseAgentTracer:
    def __init__(self, public_key: str, secret_key: str, host: str) -> None:
        from langfuse import Langfuse
        from opentelemetry.sdk.trace import TracerProvider
        # Isolate HTTP/DB instrumentation and raw attributes from this exporter.
        self._client = Langfuse(public_key=public_key, secret_key=secret_key,
                               base_url=host, timeout=5, tracer_provider=TracerProvider())

    def _start(self, context: AgentTraceContext, *, name: str, as_type: str,
               payload: Any, model: str | None = None) -> _Observation:
        try:
            from langfuse import propagate_attributes
            trace_context: dict[str, str] = {
                "trace_id": correlation_hash(context.tenant_id, context.trace_id)[:32]
            }
            parent = context.traceparent
            if parent and re.fullmatch(r"00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}", parent):
                _, trace_id, span_id, _ = parent.split("-")
                if int(trace_id, 16) and int(span_id, 16):
                    trace_context = {"trace_id": trace_id, "parent_span_id": span_id}
            metadata = {
                f"{key}_hash": correlation_hash(context.tenant_id, value)
                for key, value in {"request_id": context.request_id, "case_id": context.case_id,
                                   "workflow_id": context.workflow_id}.items()
            }
            with propagate_attributes(
                session_id=correlation_hash(context.tenant_id, context.case_id),
                user_id=(correlation_hash(context.tenant_id, context.user_id) if context.user_id else None),
                trace_name=f"agent.{context.room_type.lower()}", version=context.prompt_version,
                metadata=metadata, tags=["after-sale-flow", "redacted", context.room_type.lower()],
            ):
                return _Observation(self._client.start_observation(
                    trace_context=trace_context, name=name, as_type=as_type,
                    input=redacted_payload(payload), model=model,
                    version=context.prompt_version, metadata=metadata,
                ))
        except Exception:
            LOGGER.warning("LANGFUSE_OBSERVATION_START_FAILED")
            return _Observation(None)

    def start_generation(self, *, context: AgentTraceContext, node_name: str,
                         model: str | None, payload: Any) -> _Observation:
        return self._start(context, name=node_name, as_type="generation", payload=payload, model=model)

    @contextmanager
    def workflow(self, context: AgentTraceContext, payload: dict[str, Any]) -> Iterator[WorkflowTrace]:
        root = self._start(context, name=f"agent.{context.room_type.lower()}", as_type="span", payload=payload)
        try:
            yield root
        except BaseException as error:
            root.fail(error)
            raise
        finally:
            root.end()

    def generation(self, context: AgentTraceContext, node_name: str, model: str,
                   prompt: str, output: dict[str, Any], latency_ms: int,
                   token_usage: dict[str, int]) -> None:
        observation = self.start_generation(context=context, node_name=node_name, model=model, payload=prompt)
        observation.complete(output, metadata={"latency_ms": latency_ms}, token_usage=token_usage)
        observation.end()

    def flush(self) -> None:
        try:
            self._client.flush()
        except Exception:
            LOGGER.warning("LANGFUSE_FLUSH_FAILED")

    def shutdown(self) -> None:
        try:
            self._client.shutdown()
        except Exception:
            LOGGER.warning("LANGFUSE_SHUTDOWN_FAILED")


def build_agent_tracer(settings: Any) -> LangfuseAgentTracer | NoOpAgentTracer:
    if not settings.langfuse_enabled:
        return NoOpAgentTracer()
    return LangfuseAgentTracer(settings.langfuse_public_key, settings.langfuse_secret_key,
                              settings.langfuse_host)
