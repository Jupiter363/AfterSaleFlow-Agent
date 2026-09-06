"""OCR callbacks have one destination: Java's authoritative parse-result endpoint."""

import json

import httpx
import pytest

from app.clients import JavaCallbackResultSink
from app.models import ParseTaskCreate, ParsedDocument


@pytest.fixture
def request_body():
    return ParseTaskCreate(
        evidence_id="EVIDENCE_callback",
        case_id="CASE_callback",
        bucket="evidence-original",
        object_key="CASE_callback/EVIDENCE_callback/proof.md",
        content_type="text/markdown",
    )


@pytest.fixture
def callback_transport(monkeypatch):
    calls = []
    response_status = [200]

    def handle(request):
        calls.append(request)
        return httpx.Response(response_status[0], json={"success": True})

    client = httpx.Client
    monkeypatch.setattr(
        "app.clients.httpx.Client",
        lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs),
    )
    return calls, response_status


@pytest.mark.parametrize("explicit_callback", [False, True])
def test_success_only_posts_exact_authenticated_java_callback(
    request_body, callback_transport, explicit_callback
):
    calls, _ = callback_transport
    expected = "http://java-api-service:8080/internal/evidence/EVIDENCE_callback/parse-result"
    if explicit_callback:
        expected = "http://host.docker.internal:8081/internal/evidence/EVIDENCE_callback/parse-result"
        request_body = request_body.model_copy(update={"callback_url": expected})
    sink = JavaCallbackResultSink("http://java-api-service:8080/", "ocr-secret")
    sink.publish_success(
        request_body, ParsedDocument(text="证据解析文本", metadata={"engine": "markdown-text"})
    )

    assert len(calls) == 1  # No side-channel indexing call or second callback.
    assert calls[0].method == "POST"
    assert str(calls[0].url) == expected
    assert calls[0].headers["X-Service-Secret"] == "ocr-secret"
    assert calls[0].headers["X-Service-Identity"] == "ocr-parser-service"
    assert json.loads(calls[0].content) == {
        "status": "SUCCEEDED",
        "text": "证据解析文本",
        "metadata": {"engine": "markdown-text"},
    }


def test_failure_only_posts_java_failure_callback(request_body, callback_transport):
    calls, _ = callback_transport
    JavaCallbackResultSink("http://java-api-service:8080", "ocr-secret").publish_failure(
        request_body, "PARSE_FAILED"
    )
    assert len(calls) == 1
    assert calls[0].method == "POST"
    assert str(calls[0].url) == (
        "http://java-api-service:8080/internal/evidence/EVIDENCE_callback/parse-result"
    )
    assert calls[0].headers["X-Service-Secret"] == "ocr-secret"
    assert json.loads(calls[0].content) == {"status": "FAILED", "error_code": "PARSE_FAILED"}


@pytest.mark.parametrize("success", [False, True])
def test_java_callback_errors_still_propagate_without_retry(
    request_body, callback_transport, success
):
    calls, status = callback_transport
    status[0] = 503
    sink = JavaCallbackResultSink("http://java-api-service:8080", "ocr-secret")
    with pytest.raises(httpx.HTTPStatusError):
        if success:
            sink.publish_success(request_body, ParsedDocument(text="解析文本"))
        else:
            sink.publish_failure(request_body, "PARSE_FAILED")
    assert len(calls) == 1
