"""Frozen local Langfuse egress; no extra access to business services."""
from dataclasses import dataclass, field
from pathlib import Path

import common

UPSTREAM = "http://host.docker.internal:13000"
EXPORTER_URL = "http://model-gateway:3001"


@dataclass(frozen=True)
class ObservabilityConfiguration:
    enabled: bool
    public_key: str = field(repr=False)
    secret_key: str = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise common.ProductionError("invalid Langfuse activation discriminator")
        keys = (self.public_key, self.secret_key)
        if any(not isinstance(value, str) or len(value) < 8 or len(value) > 4096
               or value == "__GENERATED_BY_CODEX__" or any(char.isspace() for char in value) for value in keys):
            raise common.ProductionError("Langfuse activation credentials are invalid")
        if not self.enabled and keys != ("production-runtime-disabled", "production-runtime-disabled"):
            raise common.ProductionError("disabled Langfuse activation cannot retain credentials")

    @property
    def environment(self) -> dict[str, str]:
        return {"PRODUCTION_RUNTIME_LANGFUSE_ENABLED": str(self.enabled).lower(),
                "PRODUCTION_RUNTIME_LANGFUSE_PUBLIC_KEY": self.public_key,
                "PRODUCTION_RUNTIME_LOCAL_OBSERVABILITY_KEY": self.secret_key}

    @property
    def proxy_configuration(self) -> str:
        location = "location / { return 503; }"
        if self.enabled:
            # Only OTLP ingestion; no admin, media upload, reads or arbitrary proxying.
            location = f"""location = /api/public/otel/v1/traces {{
        if ($request_method != POST) {{ return 405; }}
        proxy_http_version 1.1;
        proxy_set_header Host localhost:13000;
        proxy_set_header Connection "";
        proxy_connect_timeout 2s;
        proxy_read_timeout 5s;
        proxy_send_timeout 5s;
        proxy_next_upstream off;
        proxy_pass {UPSTREAM}/api/public/otel/v1/traces;
    }}
    location / {{ return 404; }}"""
        return f"""server {{
    listen 3001;
    server_tokens off;
    access_log off;
    client_max_body_size 2m;
    {location}
}}
"""


def load(env_file: Path | None) -> ObservabilityConfiguration:
    values = common.parse_env_file(env_file) if env_file else {}
    flag = values.get("LANGFUSE_ENABLED", "false")
    if flag not in {"true", "false"}:
        raise common.ProductionError("LANGFUSE_ENABLED must explicitly be true or false")
    if flag == "false":
        return ObservabilityConfiguration(False, "production-runtime-disabled", "production-runtime-disabled")
    if values.get("LANGFUSE_PORT", "13000") != "13000" or values.get("LANGFUSE_HOST", "http://langfuse:3000") not in {
        "http://langfuse:3000", "http://localhost:13000", "http://127.0.0.1:13000",
    }:
        raise common.ProductionError("local UAT requires the fixed local Langfuse endpoint")
    keys = [values.get(name, "") for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")]
    return ObservabilityConfiguration(True, *keys)


def validate_provisioned(env: dict[str, str]) -> None:
    flag = env.get("PRODUCTION_RUNTIME_LANGFUSE_ENABLED")
    if flag not in {"true", "false"}:
        raise common.ProductionError("Langfuse activation mode is missing or invalid")
    expected = ObservabilityConfiguration(flag == "true", env["PRODUCTION_RUNTIME_LANGFUSE_PUBLIC_KEY"],
                                        env["PRODUCTION_RUNTIME_LOCAL_OBSERVABILITY_KEY"])
    path = Path(env["PRODUCTION_RUNTIME_PUBLIC_DIR"]) / "langfuse-gateway.conf"
    common.assert_regular_single_link(path, "Langfuse gateway configuration")
    if path.stat().st_size > 16384 or path.read_text(encoding="ascii") != expected.proxy_configuration:
        raise common.ProductionError("Langfuse gateway differs from its frozen activation")
