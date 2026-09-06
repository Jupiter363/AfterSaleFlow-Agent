"""Pinned isolated stores and exact telemetry-only UAT proxy contracts."""
import importlib
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/uat/production-runtime"))
config = importlib.import_module("observability_config")
common = importlib.import_module("common")


def test_langfuse_stores_are_isolated_and_digest_pinned():
    compose = yaml.safe_load((ROOT / "infra/compose/langfuse.yml").read_text())
    services = compose["services"]
    assert set(services) == {"langfuse", "langfuse-worker", "langfuse-postgresql", "langfuse-clickhouse", "langfuse-redis", "langfuse-minio", "langfuse-minio-init"}
    for name, service in services.items():
        assert "@sha256:" in service["image"]
        assert set(service.get("depends_on", {})).issubset(services)
        if name != "langfuse":
            assert not service.get("ports")
            assert service["networks"] == ["langfuse-storage"]
    assert compose["networks"]["langfuse-storage"]["internal"] is True
    assert "@langfuse-postgresql:5432/" in services["langfuse"]["environment"]["DATABASE_URL"]
    assert "noeviction" in str(services["langfuse-redis"]["command"])
    assert set(compose["volumes"]) == {"langfuse_postgresql_data", "langfuse_clickhouse_data", "langfuse_redis_data", "langfuse_minio_data"}


def test_uat_observability_configuration_is_explicit_frozen_and_private(tmp_path):
    assert config.load(None).enabled is False
    path = tmp_path / "model.env"
    path.write_text("LANGFUSE_ENABLED=true\nLANGFUSE_PUBLIC_KEY=pk-test-key\nLANGFUSE_SECRET_KEY=sk-private-key\n")
    selected = config.load(path)
    assert selected.enabled and "sk-private-key" not in repr(selected)
    text = selected.proxy_configuration
    assert "location = /api/public/otel/v1/traces" in text
    assert "if ($request_method != POST)" in text and "return 404" in text
    assert "access_log off" in text and "proxy_next_upstream off" in text
    assert "sk-private-key" not in text and "pk-test-key" not in text
    proxy = tmp_path / "langfuse-gateway.conf"
    proxy.write_text(text)
    env = {**selected.environment, "PRODUCTION_RUNTIME_PUBLIC_DIR": str(tmp_path)}
    config.validate_provisioned(env)
    proxy.write_text(text.replace("host.docker.internal", "untrusted.example"))
    with pytest.raises(common.ProductionError, match="frozen activation"):
        config.validate_provisioned(env)
    with pytest.raises(common.ProductionError, match="mode"):
        config.validate_provisioned({**env, "PRODUCTION_RUNTIME_LANGFUSE_ENABLED": "unknown"})
    with pytest.raises(common.ProductionError, match="credentials"):
        config.validate_provisioned({**env, "PRODUCTION_RUNTIME_LOCAL_OBSERVABILITY_KEY": ""})


@pytest.mark.parametrize("body", ["LANGFUSE_ENABLED=unknown", "LANGFUSE_ENABLED=true", "LANGFUSE_ENABLED=true\nLANGFUSE_PUBLIC_KEY=__GENERATED_BY_CODEX__\nLANGFUSE_SECRET_KEY=sk-test-secret"])
def test_enabled_without_credentials_fails_closed(tmp_path, body):
    path = tmp_path / "model.env"
    path.write_text(body)
    with pytest.raises(common.ProductionError):
        config.load(path)


@pytest.mark.parametrize("override", ["LANGFUSE_PORT=14000", "LANGFUSE_HOST=https://foreign.example"])
def test_local_uat_rejects_endpoint_drift(tmp_path, override):
    path = tmp_path / "model.env"
    path.write_text("LANGFUSE_ENABLED=true\nLANGFUSE_PUBLIC_KEY=pk-test-key\nLANGFUSE_SECRET_KEY=sk-test-key\n" + override)
    with pytest.raises(common.ProductionError, match="fixed local"):
        config.load(path)
