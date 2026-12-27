from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

pytestmark = pytest.mark.smoke


def _get(url: str) -> tuple[int, bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "local-llm-matrix-smoke/1.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return getattr(resp, "status", 200), resp.read(), resp.headers.get("Content-Type", "")


def test_built_site_excludes_internal_files(built_site_dir: Path) -> None:
    assert (built_site_dir / ".nojekyll").is_file()
    for forbidden in ("scripts", "tests", ".github", "sources.json", "requirements.txt"):
        assert not (built_site_dir / forbidden).exists(), f"Internal path leaked into _site: {forbidden}"


def test_all_public_endpoints_return_200_and_valid_payloads(site_base_url: str) -> None:
    endpoints = [
        ("/", "text/html"),
        ("/index.html", "text/html"),
        ("/assets/styles.css", "css"),
        ("/assets/app.js", "javascript"),
        ("/llms.txt", "text/plain"),
        ("/data/latest_models.json", "json"),
        ("/data/matrix.json", "json"),
        ("/data/stats.json", "json"),
        ("/data/history.json", "json"),
        ("/schema/latest_models.schema.json", "json"),
    ]
    for path, expected_ct in endpoints:
        status, body, ct = _get(f"{site_base_url}{path}")
        assert status == 200, f"{path} returned {status}"
        assert len(body) > 20, f"{path} unexpectedly small ({len(body)} bytes)"
        assert expected_ct in ct.lower() or (expected_ct == "javascript" and "js" in ct.lower()), f"{path}: {ct}"
        if expected_ct == "json":
            json.loads(body.decode("utf-8"))


def test_served_feeds_pass_schema_and_hash_parity(site_base_url: str) -> None:
    matrix = json.loads(_get(f"{site_base_url}/data/matrix.json")[1].decode("utf-8"))
    latest = json.loads(_get(f"{site_base_url}/data/latest_models.json")[1].decode("utf-8"))
    stats = json.loads(_get(f"{site_base_url}/data/stats.json")[1].decode("utf-8"))

    for payload, schema_name in [
        (matrix, "matrix.schema.json"),
        (latest, "latest_models.schema.json"),
        (stats, "stats.schema.json"),
    ]:
        schema = json.loads((ROOT / "schema" / schema_name).read_text(encoding="utf-8"))
        jsonschema.validate(instance=payload, schema=schema)

    assert matrix["content_hash"] == latest["content_hash"] == stats["content_hash"]
    assert stats["metrics"]["categories_count"] >= 6
    assert stats["metrics"]["models_total"] == len(latest["models"])
    assert stats["metrics"]["sources_healthy"] >= 1


def test_missing_route_returns_404(site_base_url: str) -> None:
    with pytest.raises(urllib.error.HTTPError) as exc:
        _get(f"{site_base_url}/does-not-exist.json")
    assert exc.value.code == 404
