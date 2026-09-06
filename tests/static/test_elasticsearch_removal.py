"""The next supported startup must not provision or depend on unused search infrastructure."""

import json
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "compose_path", ["docker-compose.yml", "infra/compose/production-runtime-uat.yml"]
)
def test_compose_keeps_evidence_dependencies_without_elasticsearch(compose_path):
    compose = yaml.safe_load((ROOT / compose_path).read_text(encoding="utf-8"))
    services = compose["services"]
    assert {"minio", "ocr-parser-service", "java-api-service", "temporal-server"} <= services.keys()
    assert "elasticsearch" not in json.dumps(compose).lower()
    assert "search-data" not in compose.get("networks", {})
    for service in services.values():
        assert set(service.get("depends_on", {})) <= services.keys()
        assert "ELASTICSEARCH_URL" not in service.get("environment", {})


def test_startup_manifests_scripts_and_profiles_do_not_require_search():
    paths = [
        ".env.example",
        "infra/environments/production-runtime-uat/base-images.json",
        "tools/uat/production-runtime/common.py",
        "tools/uat/production-runtime/preflight.py",
        "tools/uat/production-runtime/readiness.py",
        "tools/dev/dev-local.ps1",
        "tools/generate/generate-secrets.sh",
        "tools/generate/generate-secrets.ps1",
        "apps/domain-service/src/main/resources/application-local.yml",
        "apps/domain-service/src/production-runtime/resources/application-production-runtime.yml",
        "apps/ocr-parser/app/config.py",
    ]
    for path in paths:
        assert "elasticsearch" not in (ROOT / path).read_text(encoding="utf-8").lower(), path
    for path in [
        "tools/dev/init-es.sh",
        "infra/services/elasticsearch/init-indices.sh",
        "infra/environments/production-runtime-uat/elasticsearch/init.sh",
        "apps/domain-service/src/main/java/com/example/dispute/evidence/application/EvidenceSearchIndexer.java",
        "apps/domain-service/src/main/java/com/example/dispute/evidence/infrastructure/RestClientEvidenceSearchIndexer.java",
    ]:
        assert not (ROOT / path).exists(), path
