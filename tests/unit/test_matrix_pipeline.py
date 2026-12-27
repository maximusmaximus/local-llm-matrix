from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import security_scan
import update_matrix as um

pytestmark = pytest.mark.unit


def _gib(gb: float) -> int:
    return int(gb * (1024 ** 3))


def test_parse_quant_sizes_sums_shards_and_skips_aux() -> None:
    siblings = [
        {"rfilename": "UD-Q4_K_M/Model-UD-Q4_K_M-00001-of-00002.gguf", "size": _gib(20.0)},
        {"rfilename": "UD-Q4_K_M/Model-UD-Q4_K_M-00002-of-00002.gguf", "size": _gib(11.5)},
        {"rfilename": "MTP/dflash-Model-Q4_K_M.gguf", "size": _gib(0.25)},
        {"rfilename": "mmproj-F16.gguf", "size": _gib(0.85)},
        {"rfilename": "Q5_K_M/Model-Q5_K_M.gguf", "size": _gib(24.0)},
        {"rfilename": "README.md", "size": 1000},
    ]
    quants, mmproj, count = um.parse_quant_sizes_gib(siblings)
    assert quants["q4_k_m"] == 31.5
    assert quants["q5_k_m"] == 24.0
    assert mmproj == 0.85
    assert count == 3


def test_is_excluded_repo_blocks_tts_audio_and_gated() -> None:
    sources = um.read_json(ROOT / "sources.json")
    assert um.is_excluded_repo("audio-cpp/audio.cpp-gguf", {"pipeline_tag": "text-to-speech"}, sources)
    assert um.is_excluded_repo("org/Some-Whisper-Large-GGUF", {"pipeline_tag": "text-generation"}, sources)
    assert um.is_excluded_repo("org/Private-LLM-GGUF", {"gated": True, "pipeline_tag": "text-generation"}, sources)
    assert not um.is_excluded_repo("unsloth/Qwen4-35B-A3B-GGUF", {"pipeline_tag": "image-text-to-text"}, sources)


def test_canonical_dedup_collapses_duplicate_quants() -> None:
    k1 = um.canonical_model_key("unsloth/Qwen4-35B-A3B-GGUF", "general")
    k2 = um.canonical_model_key("ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF", "general")
    assert k1 == k2

    u1 = um.canonical_model_key("SC117/Qwen4-35B-A3B-abliterated-UD-GGUF", "uncensored_abliterated")
    u2 = um.canonical_model_key("AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF", "uncensored_abliterated")
    assert u1 == u2


def test_vram_tier_classification() -> None:
    assert um.classify_vram_tier(8.5, 10.2, False) == ("12gb", "<=12GB")
    assert um.classify_vram_tier(15.2, 18.0, False) == ("16gb", "16GB")
    assert um.classify_vram_tier(21.5, 25.0, False) == ("24gb", "24GB")
    assert um.classify_vram_tier(29.0, 34.0, True) == ("32gb", "32GB")
    assert um.classify_vram_tier(36.0, 42.0, True) == ("48gb_plus", "48GB+ MoE Offload")


def test_content_hash_stable_and_diff_detects_rank_change() -> None:
    matrix = um.read_json(ROOT / "data" / "matrix.json")
    h1 = um.compute_content_hash(matrix)
    mutated = copy.deepcopy(matrix)
    mutated["generated_at"] = "2099-01-01T00:00:00Z"
    assert um.compute_content_hash(mutated) == h1

    changes_noop, meaningful_noop = um.compute_matrix_diff(matrix, copy.deepcopy(matrix))
    assert not meaningful_noop
    assert changes_noop

    mutated["categories"][0]["models"][0]["hf_repo"] = "example/New-Top-Model-GGUF"
    mutated["categories"][0]["models"][0]["name"] = "New Top Model"
    mutated["content_hash"] = um.compute_content_hash(mutated)
    changes_chg, meaningful_chg = um.compute_matrix_diff(matrix, mutated)
    assert meaningful_chg
    assert any("New Top Model" in c for c in changes_chg)


def test_static_fallback_escapes_html_xss() -> None:
    matrix = {
        "categories": [
            {
                "id": "general",
                "label": "General <script>alert(1)</script>",
                "description": "Desc & test",
                "models": [
                    {
                        "rank": 1,
                        "name": "Evil <img src=x onerror=alert(1)>",
                        "hf_url": "https://huggingface.co/test/model",
                        "estimated_vram_q4": 12.0,
                        "estimated_vram_q5": 14.0,
                        "recommended_for": "12GB",
                        "downloads": 1234,
                        "ollama_tag": "test:latest",
                        "notes": "<b>bad</b>",
                    }
                ],
            }
        ]
    }
    html = um.render_static_fallback_html(matrix)
    assert "<script>" not in html
    assert "<img" not in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html
    assert "&lt;b&gt;bad&lt;/b&gt;" in html


def test_repository_data_schemas_hashes_and_docs_in_sync() -> None:
    ok, errs = um.verify_repository(ROOT)
    assert ok, f"Repository parity check failed: {errs}"


def test_security_scan_clean_on_repo_and_catches_leaks() -> None:
    assert security_scan.scan_repository(ROOT) == []
    # Build synthetic tokens dynamically so the file itself stays clean.
    fake_gh = "ghp_" + ("a1B2c3D4e5" * 3)
    fake_hf = "hf_" + ("x9Y8z7W6v5" * 3)
    findings = security_scan.scan_text(f"token={fake_gh}\nhf={fake_hf}\n", "synthetic.txt")
    rules = {f["rule"] for f in findings}
    assert "github_token" in rules
    assert "hf_token" in rules


def test_anti_regression_guard_rejects_empty_upstream_fixture() -> None:
    sources = um.read_json(ROOT / "sources.json")
    # Force empty queries and remove curated anchors so minimum thresholds trigger.
    stripped = copy.deepcopy(sources)
    stripped["curated_anchors"] = []
    with pytest.raises(RuntimeError, match="Anti-regression guard"):
        um.fetch_live_matrix(stripped, trigger="test", fixture_data={"queries": {}, "details": {}, "ollama": {}, "source_health": []})


def test_parse_quant_sizes_does_not_double_count_single_and_sharded() -> None:
    siblings = [
        {"rfilename": "Model-Q4_K_M.gguf", "size": _gib(30.6)},
        {"rfilename": "Model-Q4_K_M-00001-of-00002.gguf", "size": _gib(19.9)},
        {"rfilename": "Model-Q4_K_M-00002-of-00002.gguf", "size": _gib(10.7)},
        {"rfilename": "Model-FastMTP-32K.gguf", "size": _gib(0.84)},
        {"rfilename": "Model-Q4_K_P.gguf", "size": _gib(16.7)},
        {"rfilename": "Model-Q5_K_P.gguf", "size": _gib(18.8)},
    ]
    quants, _mmproj, _count = um.parse_quant_sizes_gib(siblings)
    assert quants["q4_k_m"] == 30.6
    assert quants["q5_k_m"] == 18.8


def test_estimate_vram_never_returns_q5_below_q4_or_false_small_for_iq2_giant() -> None:
    sources = um.read_json(ROOT / "sources.json")
    q4, q5 = um.estimate_vram_gb({"q4_k_m": 16.7}, 27.0, None, False, sources)
    assert q4 is not None and q5 is not None and q5 >= q4

    # Even when HF reports a tiny partial-shard gguf.total (0.11B), never report 1.7 GB!
    iq2_q4, iq2_q5 = um.estimate_vram_gb({"iq2_xs": 272.0, "q2_k": 282.8}, 0.11, None, False, sources)
    assert iq2_q4 is not None and iq2_q4 > 250.0
    assert iq2_q5 is not None and iq2_q5 >= iq2_q4


def test_ollama_hint_only_matches_exact_repos() -> None:
    sources = um.read_json(ROOT / "sources.json")
    assert um.match_ollama_hint("unsloth/Qwen4-35B-A3B-GGUF", sources) is not None
    assert um.match_ollama_hint("randomuser/Qwen4-35B-A3B-RP-Uncensored-GGUF", sources) is None
    assert um.match_ollama_hint("DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-GGUF", sources) is None


def test_matrix_has_no_q5_below_q4_and_preserves_flagship_anchors() -> None:
    latest = um.read_json(ROOT / "data" / "latest_models.json")
    for m in latest["models"]:
        q4 = m.get("estimated_vram_q4")
        q5 = m.get("estimated_vram_q5")
        if q4 is not None and q5 is not None:
            assert q5 >= q4, f"VRAM invariant violated for {m['hf_repo']}: Q4={q4}, Q5={q5}"
        quants = m.get("quant_sizes_gib") or {}
        if quants and q4 is not None:
            assert q4 >= min(quants.values()), f"VRAM {q4} GB below smallest quant {min(quants.values())} GiB for {m['hf_repo']}"
    repos = {(m["category"], m["hf_repo"]) for m in latest["models"]}
    assert ("general", "Qwen/Qwen3.8-27B") in repos
    assert ("uncensored_abliterated", "huihui-ai/Huihui-Qwen3.8-27B-abliterated") in repos
