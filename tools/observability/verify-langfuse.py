"""One real governed synthetic model call + Langfuse persisted read-back.

No case creation, domain database writes, evidence upload, or model/config changes.
Run with the agent-runtime Python environment; only a non-sensitive receipt is printed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "agent-runtime"))
sys.path.insert(0, str(ROOT / "tools" / "uat" / "production-runtime"))

import httpx
import common
import model_config
from app.harness.model_runner import HarnessModelRunner
from app.harness.prompt_composer import PromptRepository
from app.llm import LiteLlmProxyClient
from app.schemas import IntakeAnalysisOutput
from app.tracing import LangfuseAgentTracer


class ReceiptTracer(LangfuseAgentTracer):
    """Capture only public telemetry IDs; exporting remains the production code path."""
    def __init__(self, *args):
        super().__init__(*args)
        self.ids = []

    def start_generation(self, **kwargs):
        observation = super().start_generation(**kwargs)
        if observation.observation is not None:
            self.ids.append((observation.observation.trace_id, observation.observation.id))
        return observation


def verify(env_file: Path, model_env_file: Path, base_url: str) -> dict:
    parsed = urlsplit(base_url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"} or parsed.path or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("This local probe only permits an explicit local Langfuse endpoint")
    env = common.parse_env_file(env_file)
    model = model_config.load_model_configuration(model_env_file)
    model_env = common.parse_env_file(model_env_file)
    tracer = ReceiptTracer(env["LANGFUSE_PUBLIC_KEY"], env["LANGFUSE_SECRET_KEY"], base_url)
    client = LiteLlmProxyClient(model_env["DEFAULT_LLM_API_BASE"], model_config.MODEL, model.api_key,
                               timeout_seconds=90, enable_thinking=False)
    marker = "LANGFUSE_SYNTHETIC_PRIVATE_TEXT_DO_NOT_EXPORT"
    try:
        result = HarnessModelRunner(llm=client, prompts=PromptRepository(), tracer=tracer).invoke_structured(
            node_name="intake_analyze",
            case_data={"description": "合成测试：199元电水壶到货后无法通电，买家申请退货，商家要求提供故障视频。", "private_test_marker": marker},
            output_type=IntakeAnalysisOutput,
        )
        tracer.flush()
        if len(tracer.ids) != 1:
            raise RuntimeError("expected exactly one governed generation")
        trace_id, observation_id = tracer.ids[0]
        deadline = time.monotonic() + 60
        with httpx.Client(base_url=base_url, auth=(env["LANGFUSE_PUBLIC_KEY"], env["LANGFUSE_SECRET_KEY"]), timeout=5) as api:
            while True:
                # Server v3: legacy public trace API, not SDK4's v4 observations endpoint.
                response = api.get(f"/api/public/traces/{trace_id}")
                if response.status_code == 200:
                    record = response.json()
                    observations = [item for item in record.get("observations", []) if item["id"] == observation_id]
                    if observations:
                        break
                elif response.status_code != 404:
                    raise RuntimeError(f"Langfuse read-back failed with HTTP {response.status_code}")
                if time.monotonic() >= deadline:
                    raise TimeoutError("Langfuse persisted generation not observed within 60 seconds")
                time.sleep(1)
        observation = observations[0]
        wire = json.dumps(record, ensure_ascii=False)
        if marker in wire or "199元电水壶" in wire:
            raise RuntimeError("raw model input escaped the redaction boundary")
        for field in ("input", "output"):
            value = observation.get(field)
            if isinstance(value, str):
                value = json.loads(value)
            if not isinstance(value, dict) or value.get("redacted") is not True or set(value) != {"redacted", "sha256", "bytes"}:
                raise RuntimeError("persisted generation does not have the exact redacted payload")
        if observation.get("type") != "GENERATION" or observation.get("model") != model_config.MODEL or not observation.get("endTime"):
            raise RuntimeError("persisted model generation is incomplete")
        usage = observation.get("usageDetails") or observation.get("usage") or {}
        if not usage or sum(value for value in usage.values() if isinstance(value, (int, float))) <= 0:
            raise RuntimeError("persisted model token usage is missing")
        return {"status": "PASS", "trace_id": trace_id, "generation_id": observation_id,
                "model": result.model, "latency_ms": result.latency_ms, "token_usage": result.token_usage,
                "redaction": "VERIFIED_FROM_SERVER", "domain_mutations": 0}
    finally:
        tracer.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("--model-env-file", required=True, type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:13000")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.env_file, args.model_env_file, args.base_url), ensure_ascii=False))
    except Exception as error:
        # Provider errors may embed prompts/credentials; no raw exception message.
        print(f"LANGFUSE_VERIFICATION_FAILED type={type(error).__name__}", file=sys.stderr)
        raise SystemExit(1)
