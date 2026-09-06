"""Real SDK/OTLP boundary: governed calls, privacy, and non-invasive failures."""
import asyncio
import gzip
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from uuid import uuid4

import pytest
from google.protobuf.json_format import MessageToDict
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from pydantic import BaseModel

from app.harness.model_runner import HarnessModelRunner, HarnessStreamCompleted
from app.harness.prompt_composer import PromptRepository
from app.llm import StructuredGeneration, StructuredStreamCompleted, StructuredStreamDelta
from app.model_runtime.tracing import GovernedLangfuseCallback
from app.streaming import VisibleFieldSpec
from app.tracing import AgentTraceContext, LangfuseAgentTracer, NoOpAgentTracer, build_agent_tracer


@pytest.fixture
def exported():
    requests = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            data = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if self.headers.get("Content-Encoding") == "gzip":
                data = gzip.decompress(data)
            if "otel" in self.path:
                requests.append(ExportTraceServiceRequest.FromString(data))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    tracer = LangfuseAgentTracer(f"pk-test-{uuid4().hex}", "sk-test-secret", f"http://127.0.0.1:{server.server_port}")

    def spans():
        tracer.flush()
        return [span for request in requests for resource in request.resource_spans
                for scope in resource.scope_spans for span in scope.spans]

    try:
        yield tracer, spans
    finally:
        tracer.shutdown()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


class Output(BaseModel):
    answer: str


class Provider:
    _model = "test-model"
    governed_model = "test-model"

    def __init__(self, error=None):
        self.calls = 0
        self.error = error

    def governed_max_output_tokens(self, node_name):
        return 4096

    def generate(self, *, output_type, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return StructuredGeneration(value=output_type(answer="PRIVATE_OUTPUT"), model=self._model,
                                    latency_ms=12, token_usage={"input": 30, "output": 5, "total": 35})

    async def agenerate(self, **kwargs):
        await asyncio.sleep(0)
        return self.generate(**kwargs)

    def generate_stream(self, **kwargs):
        yield StructuredStreamDelta(kind="visible_delta", field="answer", delta="PRIVATE_OUTPUT")
        yield StructuredStreamCompleted(kind="completed", generation=self.generate(**kwargs))

    async def agenerate_stream(self, **kwargs):
        for update in self.generate_stream(**kwargs):
            await asyncio.sleep(0)
            yield update


def as_json(spans):
    return json.dumps([MessageToDict(span) for span in spans])


def assert_redacted_generation(span, *, model, usage):
    attributes = {item.key: item.value.string_value for item in span.attributes}
    assert attributes["langfuse.observation.model.name"] == model
    assert json.loads(attributes["langfuse.observation.usage_details"]) == usage
    # A synchronous fake can finish within one Windows wall-clock tick.
    assert 0 < span.start_time_unix_nano <= span.end_time_unix_nano
    for side in ("input", "output"):
        summary = json.loads(attributes[f"langfuse.observation.{side}"])
        assert set(summary) == {"redacted", "sha256", "bytes"}
        assert summary["redacted"] is True and summary["bytes"] > 0
        assert len(summary["sha256"]) == 64


@pytest.mark.parametrize("mode", ["sync", "async", "stream", "async_stream"])
def test_governed_calls_export_once_and_never_disclose_payload(exported, mode):
    tracer, get_spans = exported
    provider = Provider()
    runner = HarnessModelRunner(llm=provider, prompts=PromptRepository(), tracer=tracer)
    kwargs = dict(node_name="intake_analyze", case_data={"raw_text": "PRIVATE_PROMPT",
                  "agent_context": {"case_id": "FORGED_CASE_ID"}}, output_type=Output)
    if mode == "sync":
        result = runner.invoke_structured(**kwargs)
    elif mode == "async":
        result = asyncio.run(runner.ainvoke_structured(**kwargs))
    else:
        kwargs["visible_fields"] = (VisibleFieldSpec("answer", "answer"),)
        if mode == "stream":
            updates = list(runner.invoke_structured_stream(**kwargs))
        else:
            async def collect():
                return [update async for update in runner.ainvoke_structured_stream(**kwargs)]
            updates = asyncio.run(collect())
        result = next(update.generation for update in updates if isinstance(update, HarnessStreamCompleted))
    assert result.value.answer == "PRIVATE_OUTPUT" and provider.calls == 1
    spans = get_spans()
    assert len(spans) == 1
    assert spans[0].end_time_unix_nano > spans[0].start_time_unix_nano
    wire = as_json(spans)
    assert "generation" in wire and "test-model" in wire and "35" in wire
    assert "redacted" in wire and "sha256" in wire
    for forbidden in ("PRIVATE_PROMPT", "PRIVATE_OUTPUT", "FORGED_CASE_ID"):
        assert forbidden not in wire


def test_parallel_callbacks_correlate_separately_and_end_once(exported):
    tracer, get_spans = exported
    parents = ["11" * 16, "22" * 16]
    callbacks = [GovernedLangfuseCallback(tracer, node_name="intake_analyze", model="test-model",
        prompt_version="prompt.v1", trusted_context={"tenant_id": "TENANT_PRIVATE", "case_id": "CASE_PRIVATE",
        "actor_id": "USER_PRIVATE", "agent_session_id": "SESSION_PRIVATE", "agent_invocation_id": str(index),
        "room_type": "INTAKE", "traceparent": f"00-{parent}-{'ab' * 8}-01"})
        for index, parent in enumerate(parents)]
    runs = [uuid4(), uuid4()]
    for callback, run in zip(callbacks, runs):
        callback.on_chat_model_start({}, [[HumanMessage(content=[{"type": "image_url", "image_url": {"url": "PRIVATE_IMAGE"}}])]], run_id=run)
    response = LLMResult(generations=[[ChatGeneration(message=AIMessage(content="PRIVATE_OUTPUT",
        response_metadata={"reasoning_content": "PRIVATE_REASONING", "credential": "PRIVATE_KEY",
        "latency_ms": 4, "token_usage": {"input": 2, "output": 3, "total": 5, "PRIVATE_TOKEN_KEY": 999}}))]])
    callbacks[1].on_llm_end(response, run_id=runs[1])
    callbacks[0].on_llm_error(asyncio.CancelledError("PRIVATE_FAILURE"), run_id=runs[0])
    callbacks[1].on_llm_end(response, run_id=runs[1])
    spans = get_spans()
    assert len(spans) == 2
    assert {span.trace_id.hex() for span in spans} == set(parents)
    assert {span.parent_span_id.hex() for span in spans} == {"ab" * 8}
    wire = as_json(spans)
    for forbidden in ("PRIVATE_IMAGE", "PRIVATE_OUTPUT", "PRIVATE_REASONING", "PRIVATE_KEY", "PRIVATE_FAILURE",
                      "CASE_PRIVATE", "USER_PRIVATE", "SESSION_PRIVATE", "TENANT_PRIVATE", "PRIVATE_TOKEN_KEY"):
        assert forbidden not in wire
    assert "CancelledError" in wire and "ERROR" in wire
    assert not any(callback._observations for callback in callbacks)


def test_provider_exception_is_not_masked_or_retried(exported):
    tracer, get_spans = exported
    error = RuntimeError("PRIVATE_PROVIDER_FAILURE")
    provider = Provider(error)
    runner = HarnessModelRunner(llm=provider, prompts=PromptRepository(), tracer=tracer)
    with pytest.raises(RuntimeError) as caught:
        runner.invoke_structured(node_name="intake_analyze", case_data={}, output_type=Output)
    assert caught.value is error and provider.calls == 1
    wire = as_json(get_spans())
    assert "RuntimeError" in wire and "PRIVATE_PROVIDER_FAILURE" not in wire


def test_legacy_workflow_redacts_identifiers_and_payloads(exported):
    tracer, get_spans = exported
    context = AgentTraceContext("trace", "request", "PRIVATE_CASE", "PRIVATE_WORKFLOW", "PRIVATE_USER", "SYSTEM", "v1")
    with tracer.workflow(context, {"evidence": "PRIVATE_INPUT"}) as trace:
        tracer.generation(context, "intake_analyze", "test-model", "PRIVATE_PROMPT", {"reasoning": "PRIVATE_COT"}, 1, {"total": 3})
        trace.complete({"result": "PRIVATE_RESULT"})
    spans = get_spans()
    assert len(spans) == 2 and len({span.trace_id for span in spans}) == 1
    assert "PRIVATE_" not in as_json(spans)


def test_disabled_tracing_does_not_initialize_sdk(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("disabled tracing initialized SDK")
    monkeypatch.setattr("app.tracing.LangfuseAgentTracer", forbidden)
    assert isinstance(build_agent_tracer(SimpleNamespace(langfuse_enabled=False)), NoOpAgentTracer)


def test_exporter_failure_cannot_replace_business_exception(exported, monkeypatch):
    tracer, _ = exported
    def unavailable(**kwargs):
        raise ConnectionError("PRIVATE_EXPORT_FAILURE")
    monkeypatch.setattr(tracer._client, "start_observation", unavailable)
    error = ValueError("business failure")
    context = AgentTraceContext("t", "r", "c", "w", None, "SYSTEM", "v1")
    with pytest.raises(ValueError) as caught:
        with tracer.workflow(context, {}) as span:
            span.complete({})
            raise error
    assert caught.value is error


@pytest.mark.parametrize("startup_failure", [False, True])
def test_http_lifespan_owns_one_tracer_and_drains_after_graph(monkeypatch, startup_failure):
    from contextlib import asynccontextmanager
    from fastapi.testclient import TestClient
    from app import main
    from app.config import Settings

    events = []
    class Tracer(NoOpAgentTracer):
        def shutdown(self):
            events.append("trace_shutdown")

    def factory(settings):
        events.append("trace_created")
        return Tracer()

    @asynccontextmanager
    async def graph_lifespan(self, app):
        try:
            if startup_failure:
                raise RuntimeError("graph startup failure")
            yield
        finally:
            events.append("graph_closed")

    monkeypatch.setattr(main, "_build_tracer", factory)
    monkeypatch.setattr(main.GraphRuntimeHandle, "lifespan", graph_lifespan)
    settings = Settings(litellm_master_key="test-litellm-master-key", langfuse_public_key="pk-test-key",
                        langfuse_secret_key="sk-test-secret", java_service_secret="test-java-service-secret",
                        python_agent_service_secret="test-agent-service-secret", langfuse_enabled=False)
    application = main.create_app(settings)
    if startup_failure:
        with pytest.raises(RuntimeError, match="graph startup failure"):
            with TestClient(application):
                pass
    else:
        with TestClient(application):
            assert events == ["trace_created"]
    assert events == ["trace_created", "graph_closed", "trace_shutdown"]


class ReviewProvider:
    governed_model = "test-review-model"

    def __init__(self, error=None, invalid=False):
        self.calls = 0
        self.error = error
        self.invalid = invalid

    def generate(self, *, output_type, **kwargs):
        from tests.agents.test_review_output import _answer
        self.calls += 1
        if self.error is not None:
            raise self.error
        payload = {**_answer(), "answer": "PRIVATE_REVIEW_OUTPUT"}
        if self.invalid:
            payload["approval_performed"] = True
            return SimpleNamespace(value=payload)
        return StructuredGeneration(
            value=output_type.model_validate(payload), model=self.governed_model,
            latency_ms=12, token_usage={"input": 30, "output": 5, "total": 35},
            provider_attempts_used=2, repairs_used=1,
        )


def test_review_sync_and_stream_http_share_owned_tracer_and_keep_read_only_authority(exported, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    from tests.agents.test_review_output import _request
    from tests.test_api import settings

    tracer, get_spans = exported
    provider = ReviewProvider()
    monkeypatch.setattr(main, "_build_tracer", lambda _: tracer)
    monkeypatch.setattr(main, "_build_llm_client", lambda _: provider)
    request = _request().model_copy(update={"question": "PRIVATE_REVIEW_INPUT", "frozen_packet": {
        "tenant_id": "FORGED_TENANT", "actor_id": "FORGED_USER",
        "traceparent": "00-" + "ee" * 16 + "-" + "aa" * 8 + "-01",
        "image_url": "PRIVATE_IMAGE", "api_key": "PRIVATE_KEY",
    }})
    with TestClient(main.create_app(settings())) as client:
        # Unauthorized calls produce neither model calls nor observations.
        rejected = client.post("/internal/agents/review-copilot/query", json=request.model_dump(mode="json"),
                               headers={"X-Service-Secret": "wrong-secret"})
        assert rejected.status_code == 401 and provider.calls == 0
        for suffix in ("", "/stream"):
            response = client.post("/internal/agents/review-copilot/query" + suffix,
                json=request.model_dump(mode="json"), headers={"X-Service-Secret": "test-agent-service-secret"})
            assert response.status_code == 200
            assert "PRIVATE_REVIEW_OUTPUT" in response.text
            assert '"approval_performed":false' in response.text
            assert '"execution_triggered":false' in response.text
            assert '"is_final_decision":false' in response.text
        spans = get_spans()
        assert provider.calls == len(spans) == 2
        for span in spans:
            assert_redacted_generation(span, model=provider.governed_model,
                                       usage={"input": 30, "output": 5, "total": 35})
        assert len({span.trace_id for span in spans}) == 2  # Same question is still two actual calls.
        assert all(span.trace_id.hex() != "ee" * 16 for span in spans)
        wire = as_json(spans)
        for forbidden in ("PRIVATE_", "FORGED_", request.case_id, request.review_id):
            assert forbidden not in wire
        assert "review_copilot" in wire and "test-review-model" in wire and "35" in wire
        assert "transport_attempts" in wire and "repairs_used" in wire
        assert "redacted" in wire and "sha256" in wire


@pytest.mark.parametrize("failure", ["provider", "cancelled", "schema"])
def test_review_failures_export_type_only_without_retry_or_authority_relaxation(exported, failure):
    from pydantic import ValidationError
    from app.agents.model_roles import ModelReviewAnswerer
    from tests.agents.test_review_output import _request

    tracer, get_spans = exported
    error = (asyncio.CancelledError("PRIVATE_CANCELLATION") if failure == "cancelled"
             else RuntimeError("PRIVATE_PROVIDER_FAILURE") if failure == "provider" else None)
    provider = ReviewProvider(error, invalid=failure == "schema")
    with pytest.raises(type(error) if error is not None else ValidationError) as caught:
        ModelReviewAnswerer(provider, PromptRepository(), tracer=tracer)(_request())
    if error is not None:
        assert caught.value is error
    spans = get_spans()
    assert provider.calls == len(spans) == 1
    wire = as_json(spans)
    assert type(caught.value).__name__ in wire and "ERROR" in wire
    assert "PRIVATE_" not in wire


def test_review_export_update_and_end_failures_preserve_result_and_business_exception(exported, monkeypatch):
    from app.agents.model_roles import ModelReviewAnswerer
    from tests.agents.test_review_output import _request

    tracer, _ = exported
    calls = []

    class BrokenObservation:
        def update(self, **kwargs):
            calls.append("update")
            raise ConnectionError("PRIVATE_EXPORT_UPDATE")

        def end(self):
            calls.append("end")
            raise ConnectionError("PRIVATE_EXPORT_END")

    monkeypatch.setattr(tracer._client, "start_observation", lambda **_: BrokenObservation())
    provider = ReviewProvider()
    answerer = ModelReviewAnswerer(provider, PromptRepository(), tracer=tracer)
    assert answerer(_request()).answer == "PRIVATE_REVIEW_OUTPUT"
    error = RuntimeError("PRIVATE_BUSINESS_FAILURE")
    provider.error = error
    with pytest.raises(RuntimeError) as caught:
        answerer(_request())
    assert caught.value is error and provider.calls == 2
    assert calls == ["update", "end", "update", "end"]
