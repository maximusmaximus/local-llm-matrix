#!/usr/bin/env python3
"""
update_matrix.py — Live data pipeline, validator, and artifact generator for local-llm-matrix.

Fetches live Hugging Face GGUF rankings, exact sharded GGUF file sizes, Ollama availability,
and reference-guide health across all categories, computes VRAM estimates for RTX 4090/5090
class hardware, writes normalized JSON feeds, and synchronizes README.md, llms.txt, and
index.html static fallback blocks.

Runtime fetching uses Python standard library only.
Validation (--check) uses jsonschema when installed (required in CI).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import copy
import datetime as dt
import hashlib
import html as html_lib
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

USER_AGENT = "local-llm-matrix-updater/1.0 (+https://github.com/maximusmaximus/local-llm-matrix)"
HF_API_BASE = "https://huggingface.co/api/models"
OLLAMA_BASE = "https://ollama.com"

RETRYABLE_HTTP_CODES = {429, 500, 502, 503, 504}
SHARD_RE = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.IGNORECASE)
QUANT_RE = re.compile(
    r"(UD-Q[2-8]_K_(?:XL|L|M|S|P)|UD-IQ[1-4]_[A-Z]+|"
    r"Q[2-8]_K_(?:XL|L|M|S|P)|Q[2-8]_K|Q[458]_0|"
    r"IQ[1-4]_(?:XXS|XS|NL|M|S))",
    re.IGNORECASE,
)
PARAM_SIZE_RE = re.compile(r"(?<![A-Za-z0-9])(\d+(?:\.\d+)?)\s*[Bb](?![A-Za-z0-9])")
MOE_RE = re.compile(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?[Bb]-?A(\d+(?:\.\d+)?)[Bb](?![A-Za-z0-9])", re.IGNORECASE)
AUX_FILE_TOKENS = ("mmproj", "dflash", "dspark", "fastmtp", "mtp/", "/mtp", "mtp-", "imatrix", "lora", "adapter", "draft", "vocab")

QUANT_KEY_PREFERENCE = [
    ("q4_k_m", ("Q4_K_M", "UD-Q4_K_M", "Q4_K_P")),
    ("iq4_xs", ("IQ4_XS", "UD-IQ4_XS", "IQ4_NL")),
    ("q5_k_m", ("Q5_K_M", "UD-Q5_K_M", "Q5_K_P")),
    ("q6_k", ("Q6_K", "UD-Q6_K", "Q6_K_P")),
    ("q8_0", ("Q8_0", "UD-Q8_0", "UD-Q8_K_XL", "Q8_K_P")),
]


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_today() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


def read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def _build_headers(url: str, accept: str = "application/json") -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": accept,
    }
    hf_token = os.environ.get("HF_TOKEN", "").strip()
    if hf_token and urllib.parse.urlparse(url).hostname == "huggingface.co":
        headers["Authorization"] = f"Bearer {hf_token}"
    return headers


def http_fetch(
    url: str,
    timeout: float = 15.0,
    retries: int = 3,
    method: str = "GET",
    accept: str = "application/json",
    read_limit: Optional[int] = None,
) -> Tuple[Optional[bytes], Optional[int], int, Optional[str]]:
    """Fetch URL with retry/backoff. Returns (body, status_code, latency_ms, error)."""
    last_err: Optional[str] = None
    last_status: Optional[int] = None
    t0 = time.monotonic()

    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=_build_headers(url, accept), method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = getattr(resp, "status", 200)
                body = resp.read(read_limit) if read_limit is not None else resp.read()
                latency_ms = int((time.monotonic() - t0) * 1000)
                return body, status, latency_ms, None
        except urllib.error.HTTPError as exc:
            last_status = exc.code
            last_err = f"HTTP {exc.code}"
            if exc.code not in RETRYABLE_HTTP_CODES or attempt == retries:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = type(exc).__name__
            if attempt == retries:
                break
        time.sleep(min(2 ** (attempt - 1), 6))

    latency_ms = int((time.monotonic() - t0) * 1000)
    return None, last_status, latency_ms, last_err


def http_get_json(url: str, timeout: float = 15.0, retries: int = 3) -> Tuple[Any, Optional[int], int, Optional[str]]:
    body, status, latency_ms, err = http_fetch(url, timeout=timeout, retries=retries, accept="application/json")
    if err or body is None:
        return None, status, latency_ms, err
    try:
        return json.loads(body.decode("utf-8")), status, latency_ms, None
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, status, latency_ms, f"JSONDecodeError: {exc}"


def _token_pattern_matches(text_lower: str, token: str) -> bool:
    t = token.lower()
    if len(t) <= 3 and t.isalnum():
        return re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", text_lower) is not None
    return t in text_lower


def is_excluded_repo(repo_id: str, meta: Dict[str, Any], sources: Dict[str, Any]) -> bool:
    if meta.get("private") or meta.get("gated") or meta.get("disabled"):
        return True
    pipeline = (meta.get("pipeline_tag") or "").lower()
    if pipeline in {p.lower() for p in sources.get("excluded_pipelines", [])}:
        return True

    tags_lower = " ".join(str(t) for t in (meta.get("tags") or [])).lower()
    repo_lower = repo_id.lower()
    combined = f"{repo_lower} {tags_lower}"
    for token in sources.get("excluded_name_tokens", []):
        if _token_pattern_matches(repo_lower, token):
            return True
    # Extra tag-level guards for non-LLM tasks
    if "text-to-speech" in tags_lower or "automatic-speech-recognition" in tags_lower or "sentence-transformers" in tags_lower:
        return True
    # Reject repos tagged strictly as diffusers/audio/vision-only
    if "diffusers" in combined and "gguf" not in repo_lower:
        return True
    return False


def is_uncensored_repo(repo_id: str, meta: Dict[str, Any], sources: Dict[str, Any]) -> bool:
    haystack = repo_id.lower() + " " + " ".join(str(t).lower() for t in (meta.get("tags") or []))
    return any(tok.lower() in haystack for tok in sources.get("uncensored_tokens", []))


def matches_category(cat: Dict[str, Any], repo_id: str, meta: Dict[str, Any], sources: Dict[str, Any]) -> bool:
    if cat.get("exclude_uncensored") and is_uncensored_repo(repo_id, meta, sources):
        return False

    repo_lower = repo_id.lower()
    tags_lower = " ".join(str(t).lower() for t in (meta.get("tags") or []))
    pipeline = (meta.get("pipeline_tag") or "").lower()

    req_combo = cat.get("require_pipeline_or_keywords")
    if req_combo:
        allowed_pipes = {p.lower() for p in req_combo.get("pipeline_tags", [])}
        kws = req_combo.get("keywords", [])
        if pipeline in allowed_pipes:
            return True
        return any(_token_pattern_matches(repo_lower, kw) or _token_pattern_matches(tags_lower, kw) for kw in kws)

    req_kws = cat.get("require_keywords") or []
    if req_kws:
        return any(_token_pattern_matches(repo_lower, kw) for kw in req_kws)
    return True


def parse_quant_sizes_gib(siblings: Iterable[Dict[str, Any]]) -> Tuple[Dict[str, float], Optional[float], int]:
    """
    Sum sharded GGUF weights per quant label while skipping auxiliary files (mmproj, mtp, dflash, lora).
    Returns (quant_sizes_gib, mmproj_gib, gguf_weight_file_count).
    """
    groups: Dict[Tuple[str, str], Dict[str, Any]] = {}
    mmproj_sizes: List[int] = []
    weight_file_count = 0

    for sib in siblings or []:
        fname = str(sib.get("rfilename") or "")
        if not fname.lower().endswith(".gguf"):
            continue
        size_bytes = int(sib.get("size") or 0)
        if size_bytes <= 0:
            continue

        fname_lower = fname.lower()
        if "mmproj" in fname_lower:
            mmproj_sizes.append(size_bytes)
            continue
        if any(tok in fname_lower for tok in AUX_FILE_TOKENS):
            continue

        match = QUANT_RE.search(Path(fname).name)
        if not match:
            continue

        weight_file_count += 1
        quant_label = match.group(1).upper()
        shard_match = SHARD_RE.search(fname)
        is_sharded = shard_match is not None
        shard_id = shard_match.group(1) if shard_match else "single"
        base_name = SHARD_RE.sub(".gguf", fname)
        # Keep sharded sets distinct from single-file duplicates of the same model!
        group_key = (quant_label, is_sharded, base_name.lower())
        entry = groups.setdefault(group_key, {"label": quant_label, "shards": {}})
        # Deduplicate repeated shard indices inside the same group
        entry["shards"][shard_id] = max(entry["shards"].get(shard_id, 0), size_bytes)

    by_label: Dict[str, List[int]] = {}
    for entry in groups.values():
        label = entry["label"]
        total_bytes = sum(entry["shards"].values())
        by_label.setdefault(label, []).append(total_bytes)

    # Pick the largest plausible full-model weight for each quant label
    label_gib: Dict[str, float] = {
        label: round(max(sizes) / (1024 ** 3), 2)
        for label, sizes in by_label.items()
    }

    normalized: Dict[str, float] = {}
    for norm_key, candidates in QUANT_KEY_PREFERENCE:
        for cand in candidates:
            if cand in label_gib:
                normalized[norm_key] = label_gib[cand]
                break

    # Preserve fallback labels when standard Q4 isn't published (e.g. ultra-large Q2/IQ2 models)
    for extra_key, cand in [
        ("q4_0", "Q4_0"),
        ("q4_k_s", "Q4_K_S"),
        ("q3_k_m", "Q3_K_M"),
        ("q2_k", "Q2_K"),
        ("iq2_xs", "IQ2_XS"),
        ("iq2_xxs", "IQ2_XXS"),
        ("iq1_m", "IQ1_M"),
    ]:
        if extra_key not in normalized and cand in label_gib:
            normalized[extra_key] = label_gib[cand]

    mmproj_gib = round(min(mmproj_sizes) / (1024 ** 3), 2) if mmproj_sizes else None
    return normalized, mmproj_gib, weight_file_count


def extract_params_billions(repo_id: str, meta: Dict[str, Any]) -> Optional[float]:
    name = repo_id.split("/", 1)[-1]
    name_val: Optional[float] = None
    for raw in PARAM_SIZE_RE.findall(name):
        val = float(raw)
        if 0.4 <= val <= 1000.0:
            name_val = val
            break

    gguf_total = (meta.get("gguf") or {}).get("total")
    if isinstance(gguf_total, (int, float)) and gguf_total > 1e8:
        gguf_b = round(float(gguf_total) / 1e9, 2)
        # Guard against FastMTP / sidecar header counts masquerading as full model params
        if name_val is None or gguf_b >= name_val * 0.5:
            return gguf_b

    st_total = (meta.get("safetensors") or {}).get("total")
    if isinstance(st_total, (int, float)) and st_total > 1e8:
        st_b = round(float(st_total) / 1e9, 2)
        if name_val is None or st_b >= name_val * 0.5:
            return st_b

    return name_val


def detect_is_moe(repo_id: str, meta: Dict[str, Any]) -> bool:
    if MOE_RE.search(repo_id):
        return True
    tags = " ".join(str(t).lower() for t in (meta.get("tags") or []))
    arch = str((meta.get("gguf") or {}).get("architecture") or "").lower()
    return ("_moe" in tags) or ("moe" in arch) or ("-moe" in repo_id.lower())


def estimate_vram_gb(
    quant_sizes_gib: Dict[str, float],
    params_b: Optional[float],
    mmproj_gib: Optional[float],
    is_multimodal: bool,
    sources: Dict[str, Any],
) -> Tuple[Optional[float], Optional[float]]:
    cfg = sources["vram_overhead"]
    base_oh = float(cfg["runtime_and_kv_gb_base"])
    kv_per_10b = float(cfg["kv_gb_per_10b_params"])
    kv_oh = kv_per_10b * ((params_b or 14.0) / 10.0)
    vision_oh = 0.0
    if is_multimodal:
        vision_oh = mmproj_gib if mmproj_gib is not None else 0.0
    overhead = base_oh + min(kv_oh, 6.0) + vision_oh

    q4_weights = quant_sizes_gib.get("q4_k_m")
    if q4_weights is None and "iq4_xs" in quant_sizes_gib:
        q4_weights = round(quant_sizes_gib["iq4_xs"] * 1.07, 2)
    if q4_weights is None and "q4_k_s" in quant_sizes_gib:
        q4_weights = quant_sizes_gib["q4_k_s"]
    if q4_weights is None and "q4_0" in quant_sizes_gib:
        q4_weights = quant_sizes_gib["q4_0"]

    q5_weights = quant_sizes_gib.get("q5_k_m")

    low_quants = [quant_sizes_gib[k] for k in ("q3_k_m", "q2_k", "iq2_xs", "iq2_xxs", "iq1_m") if k in quant_sizes_gib]
    min_published_gib = min(low_quants) if low_quants else None

    if q4_weights is not None:
        est_q4 = round(q4_weights + overhead, 1)
    elif min_published_gib is not None and (params_b is None or params_b * float(cfg["q4_gb_per_billion_params"]) < min_published_gib * 0.85):
        # Guard against partial-shard gguf.total headers (e.g. 0.11B shard-1 on a 200+ GiB MoE).
        est_q4 = round(max(low_quants) + overhead, 1)
    elif params_b is not None:
        est_q4 = round(params_b * float(cfg["q4_gb_per_billion_params"]) + overhead, 1)
    else:
        est_q4 = None

    if q5_weights is not None:
        est_q5 = round(q5_weights + overhead, 1)
    elif params_b is not None and (min_published_gib is None or params_b * float(cfg["q5_gb_per_billion_params"]) >= min_published_gib * 0.85):
        est_q5 = round(params_b * float(cfg["q5_gb_per_billion_params"]) + overhead, 1)
    elif est_q4 is not None:
        est_q5 = round((est_q4 - overhead) * 1.19 + overhead, 1)
    else:
        est_q5 = None

    # Invariant: Q5 estimate must never be reported smaller than Q4 for the same model.
    if est_q4 is not None and est_q5 is not None and est_q5 < est_q4:
        est_q5 = round((est_q4 - overhead) * 1.19 + overhead, 1)

    return est_q4, est_q5


def classify_vram_tier(vram_q4: Optional[float], vram_q5: Optional[float], is_moe: bool) -> Tuple[str, str]:
    ref = vram_q4 if vram_q4 is not None else vram_q5
    if ref is None:
        return "24gb", "24GB+"
    if ref <= 12.0:
        return "12gb", "<=12GB"
    if ref <= 16.0:
        return "16gb", "16GB"
    if ref <= 24.0:
        return "24gb", "24GB"
    if ref <= 32.0:
        return "32gb", "32GB"
    return "48gb_plus", "48GB+ MoE Offload" if is_moe else "48GB+ / Multi-GPU"


def clean_display_name(repo_id: str) -> str:
    slug = repo_id.split("/", 1)[-1]
    slug = re.sub(r"-(?:UD|i1|GSQ-RCO|NEO(?:-[A-Z0-9]+)*|MTP|DFlash\d*|APEX|GGUF)+$", "", slug, flags=re.IGNORECASE)
    slug = re.sub(r"-GGUF$", "", slug, flags=re.IGNORECASE)
    slug = re.sub(r"-+", " ", slug).strip()
    return slug or repo_id


def canonical_model_key(repo_id: str, category_id: str) -> str:
    """
    Collapse duplicate quantizations of the same model so Top 10 stays diverse.
    In uncensored_abliterated, collapse competing abliterations/quantizers of the exact same
    base family so the user sees 10 distinct models rather than 8 Qwen4 clones.
    """
    name = repo_id.split("/", 1)[-1].lower()
    # Strip trailing packaging / quant tags iteratively
    for _ in range(3):
        name = re.sub(
            r"-(?:gguf|ud|i1|gsq|rco|mtp|dflash\d*|apex|imatrix|max|neo|q\d+_k_[msl]|q\d+_0|iq\d+_[a-z]+|bf16|fp8|fp16)$",
            "",
            name,
        )
    # Collapse common quantizer prefixes inside model name
    name = re.sub(r"^(?:huihui|llama-cpp|ggml|unsloth)-", "", name)
    name = re.sub(r"-(?:v\d+(?:\.\d+)?)$", "", name) if category_id == "uncensored_abliterated" else name
    if category_id == "uncensored_abliterated":
        name = re.sub(
            r"-(?:abliterated|obliterated|uncensored|heretic|unfiltered|refusal-removed|josiefied|lorablated)",
            "",
            name,
        )
        name = re.sub(r"-it(?=-|$)", "", name)
    else:
        name = re.sub(r"-(?:instruct|it|chat)$", "", name)
    name = re.sub(r"[^a-z0-9.]+", "-", name).strip("-")
    return name or repo_id.lower()


def quantizer_bonus(repo_id: str, trusted: List[str]) -> float:
    owner = repo_id.split("/", 1)[0].lower()
    trusted_lower = [t.lower() for t in trusted]
    if owner in trusted_lower:
        idx = trusted_lower.index(owner)
        return max(0.25, 1.5 - idx * 0.08)
    return 0.0


def compute_score(
    downloads: int,
    likes: int,
    trending: float,
    vram_q4: Optional[float],
    ollama_verified: bool,
    repo_id: str,
    trusted: List[str],
    curated: bool,
) -> float:
    dl_score = math.log10(max(downloads, 0) + 10.0) * 14.0
    like_score = math.log10(max(likes, 0) + 10.0) * 8.0
    trend_score = min(math.log10(max(trending, 0.0) + 1.0) * 10.0, 26.0)
    fit_bonus = 0.0
    if vram_q4 is not None:
        if vram_q4 <= 24.0:
            fit_bonus = 5.0
        elif vram_q4 <= 32.0:
            fit_bonus = 3.5
        elif vram_q4 <= 48.0:
            fit_bonus = 1.0
    ollama_bonus = 4.0 if ollama_verified else 0.0
    trust_bonus = quantizer_bonus(repo_id, trusted)
    curated_bonus = 2.0 if curated else 0.0
    return round(dl_score + like_score + trend_score + fit_bonus + ollama_bonus + trust_bonus + curated_bonus, 2)


def extract_license(meta: Dict[str, Any]) -> Optional[str]:
    card_lic = (meta.get("cardData") or {}).get("license")
    if isinstance(card_lic, str) and card_lic.strip():
        return card_lic.strip()
    for tag in meta.get("tags") or []:
        t = str(tag)
        if t.startswith("license:"):
            return t.split(":", 1)[1].strip()
    return None


def match_ollama_hint(repo_id: str, sources: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """Match ONLY exact repository IDs to avoid tagging random community finetunes as official Ollama models."""
    repo_lower = repo_id.lower()
    for hint in sources.get("ollama_slug_hints", []):
        exact_repos = {str(r).lower() for r in hint.get("repos", [])}
        if repo_lower in exact_repos:
            return hint["ollama_tag"], hint["check_path"]
    return None


def build_hf_search_url(query: Dict[str, Any]) -> str:
    params: List[Tuple[str, str]] = []
    for key in ("search", "filter", "pipeline_tag", "sort", "limit"):
        if key in query and query[key] is not None:
            params.append((key, str(query[key])))
    params.append(("direction", "-1"))
    for field in ("downloads", "likes", "trendingScore", "pipeline_tag", "tags", "lastModified", "cardData"):
        params.append(("expand[]", field))
    return f"{HF_API_BASE}?{urllib.parse.urlencode(params)}"


def compute_content_hash(matrix_payload: Dict[str, Any]) -> str:
    """Deterministic hash of matrix rankings, models, and config — excludes volatile timestamps/latencies."""
    canonical_categories = []
    for cat in matrix_payload.get("categories", []):
        clean_models = []
        for m in cat.get("models", []):
            clean_models.append({
                "rank": m.get("rank"),
                "name": m.get("name"),
                "hf_repo": m.get("hf_repo"),
                "gguf_repo": m.get("gguf_repo"),
                "ollama_tag": m.get("ollama_tag"),
                "ollama_verified": m.get("ollama_verified"),
                "estimated_vram_q4": m.get("estimated_vram_q4"),
                "estimated_vram_q5": m.get("estimated_vram_q5"),
                "vram_tier": m.get("vram_tier"),
                "recommended_for": m.get("recommended_for"),
                "downloads_bucket": int((m.get("downloads") or 0) // 10000),
            })
        canonical_categories.append({
            "id": cat.get("id"),
            "models": clean_models,
        })
    blob = json.dumps(
        {
            "schema_version": matrix_payload.get("schema_version"),
            "categories": canonical_categories,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def compute_matrix_diff(old_matrix: Optional[Dict[str, Any]], new_matrix: Dict[str, Any]) -> Tuple[List[str], bool]:
    if not old_matrix:
        total = sum(len(c.get("models", [])) for c in new_matrix.get("categories", []))
        return [f"Initial automated matrix snapshot with {total} ranked models across {len(new_matrix.get('categories', []))} categories."], True

    changes: List[str] = []
    old_by_cat = {c["id"]: c.get("models", []) for c in old_matrix.get("categories", [])}
    meaningful = old_matrix.get("content_hash") != new_matrix.get("content_hash")

    for cat in new_matrix.get("categories", []):
        cid = cat["id"]
        label = cat["label"]
        old_models = {m["hf_repo"]: m for m in old_by_cat.get(cid, [])}
        new_models = {m["hf_repo"]: m for m in cat.get("models", [])}

        added = [new_models[r]["name"] for r in new_models if r not in old_models]
        removed = [old_models[r]["name"] for r in old_models if r not in new_models]
        top_old = old_by_cat.get(cid, [{}])[0].get("hf_repo") if old_by_cat.get(cid) else None
        top_new = cat["models"][0]["hf_repo"] if cat.get("models") else None

        if top_old and top_new and top_old != top_new:
            changes.append(f"{label}: #1 changed to {cat['models'][0]['name']} (`{top_new}`).")
        if added:
            changes.append(f"{label}: added {', '.join(added[:3])}" + (f" (+{len(added) - 3} more)" if len(added) > 3 else "") + ".")
        if removed:
            changes.append(f"{label}: removed {', '.join(removed[:3])}" + (f" (+{len(removed) - 3} more)" if len(removed) > 3 else "") + ".")

    if not changes:
        changes = ["No ranking or VRAM tier changes detected since previous snapshot."]
    return changes, meaningful


def build_latest_models_payload(matrix: Dict[str, Any]) -> Dict[str, Any]:
    flat_models: List[Dict[str, Any]] = []
    cat_ids: List[str] = []
    for cat in matrix["categories"]:
        cat_ids.append(cat["id"])
        for m in cat["models"]:
            entry = copy.deepcopy(m)
            entry["category"] = cat["id"]
            flat_models.append(entry)

    return {
        "schema_version": matrix["schema_version"],
        "last_updated": matrix["last_updated"],
        "generated_at": matrix["generated_at"],
        "content_hash": matrix["content_hash"],
        "description": "Flat list of top recommended local LLMs per category for high-end gaming PCs (RTX 4090 24GB / RTX 5090 32GB). Pull this file from agents.",
        "categories": cat_ids,
        "models": flat_models,
    }


def build_stats_payload(matrix: Dict[str, Any], trigger: str, changes: List[str], meaningful: bool) -> Dict[str, Any]:
    all_models = [m for c in matrix["categories"] for m in c["models"]]
    unique_repos = {m["hf_repo"] for m in all_models}
    ollama_verified = sum(1 for m in all_models if m.get("ollama_verified"))
    fits_24 = sum(1 for m in all_models if m.get("vram_tier") in {"12gb", "16gb", "24gb"})
    fits_32 = sum(1 for m in all_models if m.get("vram_tier") in {"12gb", "16gb", "24gb", "32gb"})

    health = matrix.get("source_health", [])
    healthy = [h for h in health if h.get("ok")]
    latencies = [int(h["latency_ms"]) for h in healthy if h.get("latency_ms") is not None]
    avg_latency = round(sum(latencies) / len(latencies)) if latencies else None
    pct = round((len(healthy) / len(health)) * 100.0, 1) if health else 0.0

    return {
        "schema_version": matrix["schema_version"],
        "last_updated": matrix["last_updated"],
        "generated_at": matrix["generated_at"],
        "content_hash": matrix["content_hash"],
        "metrics": {
            "categories_count": len(matrix["categories"]),
            "models_total": len(all_models),
            "unique_hf_repos": len(unique_repos),
            "ollama_verified_count": ollama_verified,
            "fits_24gb_count": fits_24,
            "fits_32gb_count": fits_32,
            "sources_healthy": len(healthy),
            "sources_total": len(health),
            "sources_health_pct": pct,
            "avg_source_latency_ms": avg_latency,
        },
        "last_update": {
            "trigger": trigger,
            "meaningful_change": meaningful,
            "changes": changes,
        },
    }


def update_history(
    old_history: Optional[Dict[str, Any]],
    matrix: Dict[str, Any],
    stats: Dict[str, Any],
    max_runs: int,
) -> Dict[str, Any]:
    runs = list((old_history or {}).get("runs") or [])
    entry = {
        "timestamp": matrix["generated_at"],
        "date": matrix["last_updated"],
        "content_hash": matrix["content_hash"],
        "trigger": stats["last_update"]["trigger"],
        "meaningful_change": stats["last_update"]["meaningful_change"],
        "models_total": stats["metrics"]["models_total"],
        "sources_healthy": stats["metrics"]["sources_healthy"],
        "sources_total": stats["metrics"]["sources_total"],
        "changes": stats["last_update"]["changes"][:12],
    }
    runs.insert(0, entry)
    runs = runs[:max_runs]
    return {
        "schema_version": matrix["schema_version"],
        "total_runs": len(runs),
        "runs": runs,
    }


def _fmt_dl(val: Optional[int]) -> str:
    if not val:
        return "n/a"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"{val / 1_000:.0f}K"
    return str(val)


def _fmt_vram(m: Dict[str, Any]) -> str:
    q4 = m.get("estimated_vram_q4")
    q5 = m.get("estimated_vram_q5")
    if q4 is not None:
        return f"~{q4:.1f} GB"
    if q5 is not None:
        return f"Q5 ~{q5:.1f} GB"
    return "TBD"


def render_readme_section(matrix: Dict[str, Any], stats: Dict[str, Any]) -> str:
    met = stats["metrics"]
    lines = [
        f"> **Live Snapshot:** `{matrix['last_updated']}` · `{met['models_total']}` ranked entries across `{met['categories_count']}` categories · "
        f"`{met['fits_24gb_count']}` fit RTX 4090 (24 GB) · `{met['fits_32gb_count']}` fit RTX 5090 (32 GB) · "
        f"Sources healthy: `{met['sources_healthy']}/{met['sources_total']}` · Hash: `{matrix['content_hash'][:12]}`",
        "",
    ]
    for cat in matrix["categories"]:
        lines.append(f"### {cat['label']}")
        lines.append("")
        lines.append("| # | Model | Est. VRAM (Q4) | Tier | Downloads | Pull / Repo |")
        lines.append("| :-: | --- | :-: | :-: | :-: | --- |")
        for m in cat["models"][:5]:
            name_esc = m["name"].replace("|", "/")
            repo_link = f"[{name_esc}]({m['hf_url']})"
            pull = f"`{m['ollama_tag']}`"
            lines.append(
                f"| {m['rank']} | {repo_link} | {_fmt_vram(m)} | `{m['recommended_for']}` | {_fmt_dl(m.get('downloads'))} | {pull} |"
            )
        lines.append("")
    lines.append(
        "_Showing Top 5 per category above. See the [interactive GitHub Pages site](https://maximusmaximus.github.io/local-llm-matrix/) "
        "or [`data/matrix.json`](data/matrix.json) for full Top 10 rankings, exact GGUF shard sizes, and expandable details._"
    )
    return "\n".join(lines)


def render_llms_txt(matrix: Dict[str, Any], stats: Dict[str, Any]) -> str:
    met = stats["metrics"]
    lines = [
        "# Local LLM Matrix for High-End Home Gaming PCs",
        "",
        f"Last Updated: {matrix['last_updated']}",
        f"Generated At: {matrix['generated_at']}",
        f"Content Hash: {matrix['content_hash']}",
        f"Categories: {met['categories_count']} | Ranked Models: {met['models_total']} | Healthy Sources: {met['sources_healthy']}/{met['sources_total']}",
        "",
        "## Machine-Readable Endpoints",
        "- https://maximusmaximus.github.io/local-llm-matrix/data/latest_models.json (flat agent list)",
        "- https://maximusmaximus.github.io/local-llm-matrix/data/matrix.json (full Top 10 per category + VRAM & health)",
        "- https://maximusmaximus.github.io/local-llm-matrix/data/stats.json (lightweight health & hash)",
        "- https://maximusmaximus.github.io/local-llm-matrix/data/history.json (rolling update log)",
        "",
    ]
    for cat in matrix["categories"]:
        lines.append(f"## {cat['label']} ({cat['id']})")
        for m in cat["models"]:
            lines.append(
                f"{m['rank']}. {m['name']} | vram_q4={m.get('estimated_vram_q4')}GB | tier={m['recommended_for']} | "
                f"ollama={m['ollama_tag']} | hf={m['hf_repo']} | downloads={m.get('downloads')}"
            )
        lines.append("")
    return "\n".join(lines)


def render_static_fallback_html(matrix: Dict[str, Any]) -> str:
    parts: List[str] = []
    for cat in matrix["categories"]:
        rows: List[str] = []
        for m in cat["models"]:
            name_e = html_lib.escape(m["name"])
            vram_e = html_lib.escape(_fmt_vram(m))
            tier_e = html_lib.escape(m["recommended_for"])
            tag_e = html_lib.escape(m["ollama_tag"])
            hf_url_e = html_lib.escape(m["hf_url"], quote=True)
            notes_e = html_lib.escape(m["notes"])
            dl_e = html_lib.escape(_fmt_dl(m.get("downloads")))
            rows.append(
                f"<tr><td>{m['rank']}</td>"
                f"<td><a href=\"{hf_url_e}\" target=\"_blank\" rel=\"noopener noreferrer\">{name_e}</a></td>"
                f"<td>{vram_e}</td><td>{tier_e}</td><td>{dl_e}</td>"
                f"<td><code>{tag_e}</code></td>"
                f"<td><details><summary>i</summary><p>{notes_e}</p></details></td></tr>"
            )
        parts.append(
            f"<section class=\"fallback-cat\" data-cat=\"{html_lib.escape(cat['id'], quote=True)}\">"
            f"<h3>{html_lib.escape(cat['label'])}</h3>"
            f"<p class=\"cat-desc\">{html_lib.escape(cat['description'])}</p>"
            f"<div class=\"table-wrap\"><table><thead><tr>"
            f"<th>Rank</th><th>Model</th><th>Est. VRAM</th><th>Tier</th><th>Downloads</th><th>Ollama / HF Pull</th><th>Info</th>"
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>"
        )
    return "\n".join(parts)


def replace_marker_block(text: str, start_marker: str, end_marker: str, body: str, label: str) -> str:
    s_idx = text.find(start_marker)
    e_idx = text.find(end_marker)
    if s_idx == -1 or e_idx == -1 or e_idx < s_idx:
        raise ValueError(f"Missing marker pair ({start_marker} .. {end_marker}) in {label}")
    before = text[: s_idx + len(start_marker)]
    after = text[e_idx:]
    return f"{before}\n{body}\n{after}"


def sync_docs_files(root: Path, matrix: Dict[str, Any], stats: Dict[str, Any]) -> None:
    readme_path = root / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    readme = re.sub(
        r"\*\*Last Updated:\*\*\s*\d{4}-\d{2}-\d{2}",
        f"**Last Updated:** {matrix['last_updated']}",
        readme,
        count=1,
    )
    readme = replace_marker_block(
        readme,
        "<!-- MATRIX:START -->",
        "<!-- MATRIX:END -->",
        render_readme_section(matrix, stats),
        "README.md",
    )
    write_text(readme_path, readme)

    write_text(root / "llms.txt", render_llms_txt(matrix, stats))

    index_path = root / "index.html"
    index_html = index_path.read_text(encoding="utf-8")
    index_html = re.sub(
        r'(<meta\s+name="matrix-updated"\s+content=")[^"]*(")',
        rf'\g<1>{matrix["last_updated"]}\g<2>',
        index_html,
        count=1,
    )
    index_html = re.sub(
        r'(<meta\s+name="matrix-hash"\s+content=")[^"]*(")',
        rf'\g<1>{matrix["content_hash"][:16]}\g<2>',
        index_html,
        count=1,
    )
    index_html = re.sub(
        r'(<span\s+id="last-updated-text">)[^<]*(</span>)',
        rf'\g<1>{matrix["last_updated"]}\g<2>',
        index_html,
        count=1,
    )
    index_html = replace_marker_block(
        index_html,
        "<!-- STATIC_FALLBACK:START -->",
        "<!-- STATIC_FALLBACK:END -->",
        render_static_fallback_html(matrix),
        "index.html",
    )
    write_text(index_path, index_html)


def _fetch_detail_and_ollama(
    repo_id: str,
    sources: Dict[str, Any],
    ollama_cache: Dict[str, Tuple[bool, Optional[int]]],
    check_ollama: bool = True,
) -> Tuple[Optional[Dict[str, Any]], bool, Optional[str], Optional[str]]:
    detail_url = f"{HF_API_BASE}/{urllib.parse.quote(repo_id, safe='/')}?blobs=true"
    detail, _status, _lat, _err = http_get_json(detail_url, timeout=15.0, retries=2)

    hint = match_ollama_hint(repo_id, sources)
    ollama_tag: Optional[str] = None
    ollama_url: Optional[str] = None
    ollama_verified = False

    if hint and check_ollama:
        tag, check_path = hint
        if check_path not in ollama_cache:
            _body, o_status, _o_lat, o_err = http_fetch(
                f"{OLLAMA_BASE}/{check_path}",
                timeout=10.0,
                retries=2,
                method="GET",
                accept="text/html",
                read_limit=2048,
            )
            ollama_cache[check_path] = (o_err is None and o_status == 200, o_status)
        ok, _ = ollama_cache[check_path]
        if ok:
            ollama_tag = tag
            ollama_url = f"{OLLAMA_BASE}/{check_path}"
            ollama_verified = True

    return detail, ollama_verified, ollama_tag, ollama_url


def fetch_live_matrix(
    sources: Dict[str, Any],
    trigger: str,
    fixture_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Fetch live upstream datasets and compile ranked matrix payload."""
    limits = sources["limits"]
    top_n = int(limits["top_n_per_category"])
    trusted = list(sources.get("trusted_quantizers", []))
    enrich_limit = int(limits.get("blob_enrich_candidates_per_category", 16))

    source_health: List[Dict[str, Any]] = []
    query_cache: Dict[str, List[Dict[str, Any]]] = {}
    detail_cache: Dict[str, Optional[Dict[str, Any]]] = {}
    ollama_cache: Dict[str, Tuple[bool, Optional[int]]] = {}

    if fixture_data is not None:
        query_cache = dict(fixture_data.get("queries", {}))
        detail_cache = dict(fixture_data.get("details", {}))
        ollama_cache = {k: (bool(v), 200 if v else 404) for k, v in fixture_data.get("ollama", {}).items()}
        source_health = list(fixture_data.get("source_health", []))
    else:
        # Probe reference guides & HF/Ollama health in parallel
        def probe_guide(g: Dict[str, Any]) -> Dict[str, Any]:
            accept = "application/json" if g.get("kind") == "api" else "text/html"
            _body, status, lat, err = http_fetch(g["url"], timeout=12.0, retries=2, accept=accept, read_limit=1024)
            ok = err is None and status is not None and 200 <= status < 400
            return {
                "id": g["id"],
                "name": g["name"],
                "url": g.get("display_url") or g["url"],
                "ok": ok,
                "status_code": status,
                "latency_ms": lat,
                "error": err,
            }

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            source_health = list(pool.map(probe_guide, sources.get("reference_guides", [])))

        # Execute all unique HF category queries concurrently
        unique_urls: List[str] = []
        for cat in sources["categories"]:
            for q in cat.get("queries", []):
                u = build_hf_search_url(q)
                if u not in unique_urls:
                    unique_urls.append(u)

        def run_query(u: str) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
            payload, _st, _lat, err = http_get_json(u, timeout=15.0, retries=3)
            if isinstance(payload, list):
                return u, payload, None
            return u, [], err or "unexpected_response"

        query_errors = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for u, items, err in pool.map(run_query, unique_urls):
                query_cache[u] = items
                if err:
                    query_errors += 1

        if unique_urls and query_errors == len(unique_urls):
            raise RuntimeError("All Hugging Face API queries failed; aborting to avoid overwriting live data.")

    # Collect curated anchors per category
    anchors_by_cat: Dict[str, List[Dict[str, Any]]] = {}
    for anchor in sources.get("curated_anchors", []):
        anchors_by_cat.setdefault(anchor["category"], []).append(anchor)

    # First pass: shortlist unique candidate repos needing ?blobs=true enrichment
    cat_candidates: Dict[str, Dict[str, Dict[str, Any]]] = {}
    repos_to_enrich: List[str] = []
    seen_enrich = set()

    for cat in sources["categories"]:
        cid = cat["id"]
        by_canonical: Dict[str, Dict[str, Any]] = {}

        for q in cat.get("queries", []):
            u = build_hf_search_url(q)
            raw_items = query_cache.get(u, [])
            for meta in raw_items:
                repo_id = str(meta.get("id") or "")
                if not repo_id or "/" not in repo_id:
                    continue
                if is_excluded_repo(repo_id, meta, sources):
                    continue
                if not matches_category(cat, repo_id, meta, sources):
                    continue
                # For efficient category, skip obviously giant repos before detail fetch
                if cat.get("max_q4_vram_gb"):
                    est_p = extract_params_billions(repo_id, meta)
                    if est_p is not None and est_p > (float(cat["max_q4_vram_gb"]) / 0.55):
                        continue

                key = canonical_model_key(repo_id, cid)
                dl = int(meta.get("downloads") or 0)
                likes = int(meta.get("likes") or 0)
                trend = float(meta.get("trendingScore") or 0.0)
                rough = compute_score(dl, likes, trend, None, False, repo_id, trusted, False)
                existing = by_canonical.get(key)
                if existing is None or rough > existing["_rough"]:
                    meta_copy = dict(meta)
                    meta_copy["_rough"] = rough
                    meta_copy["_curated"] = False
                    by_canonical[key] = meta_copy

        shortlist = sorted(by_canonical.values(), key=lambda x: x["_rough"], reverse=True)[:enrich_limit]
        cat_candidates[cid] = {m["id"]: m for m in shortlist}
        for m in shortlist:
            if m["id"] not in seen_enrich:
                seen_enrich.add(m["id"])
                repos_to_enrich.append(m["id"])

        for anchor in anchors_by_cat.get(cid, []):
            for key_field in ("hf_repo", "gguf_repo"):
                rid = anchor.get(key_field)
                if rid and rid not in seen_enrich:
                    seen_enrich.add(rid)
                    repos_to_enrich.append(rid)

    # Enrich details + Ollama availability concurrently (live mode)
    ollama_verified_map: Dict[str, Tuple[bool, Optional[str], Optional[str]]] = {}
    if fixture_data is None:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futs = {
                pool.submit(_fetch_detail_and_ollama, rid, sources, ollama_cache, True): rid
                for rid in repos_to_enrich
            }
            for fut in concurrent.futures.as_completed(futs):
                rid = futs[fut]
                try:
                    detail, o_ok, o_tag, o_url = fut.result()
                    detail_cache[rid] = detail
                    ollama_verified_map[rid] = (o_ok, o_tag, o_url)
                except Exception:
                    detail_cache[rid] = None
                    ollama_verified_map[rid] = (False, None, None)
    else:
        for rid in repos_to_enrich:
            hint = match_ollama_hint(rid, sources)
            if hint and ollama_cache.get(hint[1], (False, 404))[0]:
                ollama_verified_map[rid] = (True, hint[0], f"{OLLAMA_BASE}/{hint[1]}")
            else:
                ollama_verified_map[rid] = (False, None, None)

    # Second pass: assemble final normalized ranked Top 10 per category
    final_categories: List[Dict[str, Any]] = []
    for cat in sources["categories"]:
        cid = cat["id"]
        is_multimodal_cat = cid == "multimodal"
        entries_by_key: Dict[str, Dict[str, Any]] = {}

        # Merge live HF candidates
        for rid, base_meta in cat_candidates.get(cid, {}).items():
            detail = detail_cache.get(rid) or {}
            merged = dict(base_meta)
            merged.update({k: v for k, v in detail.items() if v is not None})

            quant_sizes, mmproj_gib, gguf_count = parse_quant_sizes_gib(merged.get("siblings") or [])
            # Drop repos with blobs inspected that have zero GGUF weight files
            if detail and merged.get("siblings") is not None and gguf_count == 0:
                continue

            params_b = extract_params_billions(rid, merged)
            is_moe = detect_is_moe(rid, merged)
            pipe = (merged.get("pipeline_tag") or "").lower()
            est_q4, est_q5 = estimate_vram_gb(
                quant_sizes,
                params_b,
                mmproj_gib,
                is_multimodal=(is_multimodal_cat or pipe == "image-text-to-text"),
                sources=sources,
            )

            max_vram = cat.get("max_q4_vram_gb")
            if max_vram is not None:
                if est_q4 is None or est_q4 > float(max_vram):
                    continue

            tier, rec = classify_vram_tier(est_q4, est_q5, is_moe)
            downloads = int(merged.get("downloads") or 0)
            likes = int(merged.get("likes") or 0)
            trending = round(float(merged.get("trendingScore") or 0.0), 1)
            o_ok, o_tag, o_url = ollama_verified_map.get(rid, (False, None, None))
            if not o_tag:
                quant_suffix = next(
                    (tag for key, tag in [
                        ("q4_k_m", "Q4_K_M"),
                        ("iq4_xs", "IQ4_XS"),
                        ("q4_k_s", "Q4_K_S"),
                        ("q4_0", "Q4_0"),
                        ("q3_k_m", "Q3_K_M"),
                        ("q2_k", "Q2_K"),
                        ("iq2_xs", "IQ2_XS"),
                        ("iq2_xxs", "IQ2_XXS"),
                        ("iq1_m", "IQ1_M"),
                    ] if key in quant_sizes),
                    "Q4_K_M",
                )
                o_tag = f"hf.co/{rid}:{quant_suffix}"

            ctx = (merged.get("gguf") or {}).get("context_length")
            arch = (merged.get("gguf") or {}).get("architecture")
            lic = extract_license(merged)
            mod_at = merged.get("lastModified")
            score = compute_score(downloads, likes, trending, est_q4, o_ok, rid, trusted, False)

            note_bits = []
            if arch:
                note_bits.append(f"Arch: {arch}")
            if is_moe:
                note_bits.append("MoE (can offload experts to 64GB+ system RAM)")
            if lic:
                note_bits.append(f"License: {lic}")
            if ctx:
                note_bits.append(f"Max ctx: {ctx:,}")
            if mmproj_gib:
                note_bits.append(f"Includes +{mmproj_gib:.2f} GiB mmproj vision projector")
            if quant_sizes.get("q4_k_m"):
                note_bits.append(f"Exact Q4_K_M GGUF: {quant_sizes['q4_k_m']:.2f} GiB (+KV/runtime)")
            notes = ". ".join(note_bits) + "." if note_bits else "Top-ranked open-weight GGUF model on Hugging Face."

            key = canonical_model_key(rid, cid)
            entry = {
                "rank": 1,
                "name": clean_display_name(rid),
                "hf_repo": rid,
                "gguf_repo": rid,
                "hf_url": f"https://huggingface.co/{rid}",
                "ollama_tag": o_tag,
                "ollama_url": o_url,
                "ollama_verified": o_ok,
                "estimated_vram_q4": est_q4,
                "estimated_vram_q5": est_q5,
                "quant_sizes_gib": quant_sizes,
                "recommended_for": rec,
                "vram_tier": tier,
                "downloads": downloads,
                "likes": likes,
                "trending_score": trending,
                "context_length": int(ctx) if isinstance(ctx, (int, float)) else None,
                "architecture": str(arch) if arch else None,
                "is_moe": is_moe,
                "license": lic,
                "curated": False,
                "score": score,
                "last_modified": str(mod_at) if mod_at else None,
                "source": "huggingface_api",
                "notes": notes,
            }
            existing = entries_by_key.get(key)
            if existing is None or entry["score"] > existing["score"]:
                entries_by_key[key] = entry

        # Merge curated anchors (preserving original entries & editorial notes!)
        for anchor in anchors_by_cat.get(cid, []):
            hf_repo = anchor["hf_repo"]
            gguf_repo = anchor.get("gguf_repo") or hf_repo
            base_d = detail_cache.get(hf_repo) or {}
            gguf_d = detail_cache.get(gguf_repo) or {}

            quant_sizes, mmproj_gib, _ = parse_quant_sizes_gib(gguf_d.get("siblings") or [])
            params_b = extract_params_billions(gguf_repo, gguf_d) or extract_params_billions(hf_repo, base_d)
            is_moe = detect_is_moe(hf_repo, base_d) or detect_is_moe(gguf_repo, gguf_d)
            est_q4, est_q5 = estimate_vram_gb(
                quant_sizes,
                params_b,
                mmproj_gib,
                is_multimodal=(is_multimodal_cat or (base_d.get("pipeline_tag") == "image-text-to-text")),
                sources=sources,
            )
            if est_q4 is None:
                est_q4 = anchor.get("estimated_vram_q4")
            if est_q5 is None:
                est_q5 = anchor.get("estimated_vram_q5")

            # Use live GGUF downloads if available and higher, else base repo downloads
            downloads = max(int(base_d.get("downloads") or 0), int(gguf_d.get("downloads") or 0))
            likes = max(int(base_d.get("likes") or 0), int(gguf_d.get("likes") or 0))
            trending = round(max(float(base_d.get("trendingScore") or 0.0), float(gguf_d.get("trendingScore") or 0.0)), 1)
            tier, rec = classify_vram_tier(est_q4, est_q5, is_moe)
            rec = anchor.get("recommended_for") or rec
            o_tag = anchor["ollama_tag"]
            o_ok, _, o_url = ollama_verified_map.get(hf_repo, (False, None, None))
            if not o_ok:
                o_ok, _, o_url = ollama_verified_map.get(gguf_repo, (False, None, None))
            if not o_tag.startswith("hf.co/") and o_url is None:
                slug_path = o_tag.split(":", 1)[0]
                o_url = f"{OLLAMA_BASE}/{slug_path}" if "/" in slug_path else f"{OLLAMA_BASE}/library/{slug_path}"

            ctx = (gguf_d.get("gguf") or {}).get("context_length") or (base_d.get("gguf") or {}).get("context_length")
            arch = (gguf_d.get("gguf") or {}).get("architecture") or (base_d.get("gguf") or {}).get("architecture")
            lic = extract_license(base_d) or extract_license(gguf_d)
            mod_at = gguf_d.get("lastModified") or base_d.get("lastModified")
            score = compute_score(downloads, likes, trending, est_q4, o_ok, gguf_repo, trusted, True)

            key = canonical_model_key(hf_repo, cid)
            entries_by_key[key] = {
                "rank": 1,
                "name": anchor["name"],
                "hf_repo": hf_repo,
                "gguf_repo": gguf_repo,
                "hf_url": f"https://huggingface.co/{hf_repo}",
                "ollama_tag": o_tag,
                "ollama_url": o_url,
                "ollama_verified": o_ok,
                "estimated_vram_q4": est_q4,
                "estimated_vram_q5": est_q5,
                "quant_sizes_gib": quant_sizes,
                "recommended_for": rec,
                "vram_tier": tier,
                "downloads": downloads,
                "likes": likes,
                "trending_score": trending,
                "context_length": int(ctx) if isinstance(ctx, (int, float)) else None,
                "architecture": str(arch) if arch else None,
                "is_moe": is_moe,
                "license": lic,
                "curated": True,
                "score": score,
                "last_modified": str(mod_at) if mod_at else None,
                "source": "curated+huggingface_api",
                "notes": anchor["notes"],
            }

        ranked = sorted(
            entries_by_key.values(),
            key=lambda item: (item["score"], item.get("downloads") or 0),
            reverse=True,
        )[:top_n]
        for idx, item in enumerate(ranked, start=1):
            item["rank"] = idx

        if ranked:
            final_categories.append({
                "id": cid,
                "label": cat["label"],
                "short_label": cat["short_label"],
                "description": cat["description"],
                "models": ranked,
            })

    # Anti-regression circuit breaker
    total_models = sum(len(c["models"]) for c in final_categories)
    if len(final_categories) < int(limits["min_categories_required"]):
        raise RuntimeError(
            f"Anti-regression guard: only {len(final_categories)} categories populated "
            f"(minimum {limits['min_categories_required']})."
        )
    if total_models < int(limits["min_total_models_required"]):
        raise RuntimeError(
            f"Anti-regression guard: only {total_models} models populated "
            f"(minimum {limits['min_total_models_required']})."
        )

    matrix: Dict[str, Any] = {
        "schema_version": sources["schema_version"],
        "last_updated": utc_today(),
        "generated_at": utc_now_iso(),
        "content_hash": "",
        "vram_tiers": sources["vram_tiers"],
        "categories": final_categories,
        "source_health": source_health,
        "reference_guides": [
            {"id": g["id"], "name": g["name"], "url": g["display_url"], "role": g["role"]}
            for g in sources.get("reference_guides", [])
        ],
        "methodology": {
            "ranking_formula": "Composite score = log10(downloads+10)*14 + log10(likes+10)*8 + min(log10(trending+1)*10, 26) + VRAM-fit bonus (<=24GB +5, <=32GB +3.5, <=48GB +1) + Ollama-verified bonus (+4) + trusted-quantizer bonus + curated bonus (+2).",
            "vram_estimation": "Exact sharded GGUF file weights in GiB (excluding MTP/dflash/LoRA auxiliary files) + ~1.6 GiB runtime/KV base + scaled KV cache (plus mmproj for vision models). Falls back to ~0.60 GB/B (Q4) and ~0.72 GB/B (Q5) from safetensors parameter count when GGUF blobs are unavailable.",
            "deduplication": "Canonical model key collapses competing quantizations/repacks of the same model per category, preferring trusted quantizers and curated anchors so every Top 10 list stays diverse.",
            "trigger": trigger,
        },
    }
    matrix["content_hash"] = compute_content_hash(matrix)
    return matrix


def _validate_with_schema(payload: Dict[str, Any], schema_path: Path) -> List[str]:
    try:
        import jsonschema
    except ImportError:
        return [f"jsonschema package is required for strict schema validation ({schema_path.name})."]

    schema = read_json(schema_path)
    validator = jsonschema.Draft202012Validator(schema)
    errs = []
    for error in sorted(validator.iter_errors(payload), key=lambda e: list(e.absolute_path)):
        loc = ".".join(str(p) for p in error.absolute_path) or "$"
        errs.append(f"{schema_path.name} @ {loc}: {error.message}")
    return errs


def verify_repository(root: Path) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    data_dir = root / "data"
    schema_dir = root / "schema"

    required_files = [
        data_dir / "matrix.json",
        data_dir / "latest_models.json",
        data_dir / "stats.json",
        data_dir / "history.json",
        root / "README.md",
        root / "llms.txt",
        root / "index.html",
        root / "assets" / "app.js",
        root / "assets" / "styles.css",
    ]
    for path in required_files:
        if not path.is_file():
            errors.append(f"Missing required file: {path.relative_to(root)}")
    if errors:
        return False, errors

    matrix = read_json(data_dir / "matrix.json")
    latest = read_json(data_dir / "latest_models.json")
    stats = read_json(data_dir / "stats.json")
    history = read_json(data_dir / "history.json")

    errors.extend(_validate_with_schema(matrix, schema_dir / "matrix.schema.json"))
    errors.extend(_validate_with_schema(latest, schema_dir / "latest_models.schema.json"))
    errors.extend(_validate_with_schema(stats, schema_dir / "stats.schema.json"))

    expected_hash = compute_content_hash(matrix)
    if matrix.get("content_hash") != expected_hash:
        errors.append(f"matrix.json content_hash mismatch: got {matrix.get('content_hash')}, expected {expected_hash}")
    if latest.get("content_hash") != matrix.get("content_hash"):
        errors.append("latest_models.json content_hash does not match matrix.json")
    if stats.get("content_hash") != matrix.get("content_hash"):
        errors.append("stats.json content_hash does not match matrix.json")
    if latest.get("last_updated") != matrix.get("last_updated"):
        errors.append("latest_models.json last_updated does not match matrix.json")
    if stats.get("last_updated") != matrix.get("last_updated"):
        errors.append("stats.json last_updated does not match matrix.json")

    expected_total = sum(len(c.get("models", [])) for c in matrix.get("categories", []))
    if len(latest.get("models", [])) != expected_total:
        errors.append(f"latest_models.json count ({len(latest.get('models', []))}) != matrix total ({expected_total})")
    if stats.get("metrics", {}).get("models_total") != expected_total:
        errors.append("stats.json metrics.models_total does not match matrix total")

    if history.get("total_runs") != len(history.get("runs", [])):
        errors.append("history.json total_runs does not match len(runs)")
    if not history.get("runs") or history["runs"][0].get("timestamp") != matrix.get("generated_at"):
        errors.append("history.json latest entry timestamp does not match matrix.json generated_at")

    readme = (root / "README.md").read_text(encoding="utf-8")
    llms = (root / "llms.txt").read_text(encoding="utf-8")
    index_html = (root / "index.html").read_text(encoding="utf-8")

    if f"**Last Updated:** {matrix['last_updated']}" not in readme:
        errors.append("README.md Last Updated date is out of sync with matrix.json")
    if matrix["content_hash"][:12] not in readme:
        errors.append("README.md content hash is out of sync with matrix.json")
    if matrix["content_hash"] not in llms:
        errors.append("llms.txt content hash is out of sync with matrix.json")
    if f'content="{matrix["last_updated"]}"' not in index_html:
        errors.append("index.html matrix-updated meta tag is out of sync with matrix.json")
    if f'content="{matrix["content_hash"][:16]}"' not in index_html:
        errors.append("index.html matrix-hash meta tag is out of sync with matrix.json")
    for cat in matrix.get("categories", []):
        if cat["id"] not in llms:
            errors.append(f"llms.txt missing category {cat['id']}")
        if f'data-cat="{cat["id"]}"' not in index_html:
            errors.append(f"index.html static fallback missing category {cat['id']}")

    return len(errors) == 0, errors


def run_update(
    root: Path,
    allow_live_fetch: bool,
    force: bool,
    trigger: str,
    fixture_dir: Optional[Path] = None,
) -> int:
    sources = read_json(root / "sources.json")
    matrix_path = root / "data" / "matrix.json"
    history_path = root / "data" / "history.json"
    old_matrix = read_json(matrix_path) if matrix_path.is_file() else None
    old_history = read_json(history_path) if history_path.is_file() else None

    if fixture_dir is not None:
        fixture_data = read_json(fixture_dir / "hf_fixture.json")
        new_matrix = fetch_live_matrix(sources, trigger=trigger, fixture_data=fixture_data)
    elif allow_live_fetch:
        new_matrix = fetch_live_matrix(sources, trigger=trigger)
    else:
        if old_matrix is None:
            raise RuntimeError("No existing data/matrix.json and --allow-live-fetch not specified.")
        new_matrix = copy.deepcopy(old_matrix)
        new_matrix["content_hash"] = compute_content_hash(new_matrix)

    changes, meaningful = compute_matrix_diff(old_matrix, new_matrix)

    if old_matrix is not None and not meaningful and not force:
        print(f"UNCHANGED: content_hash={new_matrix['content_hash'][:12]} (skipping write; use --force to refresh)")
        return 0

    stats = build_stats_payload(new_matrix, trigger=trigger, changes=changes, meaningful=meaningful)
    latest = build_latest_models_payload(new_matrix)
    history = update_history(
        old_history,
        new_matrix,
        stats,
        max_runs=int(sources["limits"].get("max_history_runs", 60)),
    )

    write_json(matrix_path, new_matrix)
    write_json(root / "data" / "latest_models.json", latest)
    write_json(root / "data" / "stats.json", stats)
    write_json(history_path, history)
    sync_docs_files(root, new_matrix, stats)

    print(
        f"UPDATED: date={new_matrix['last_updated']} categories={stats['metrics']['categories_count']} "
        f"models={stats['metrics']['models_total']} hash={new_matrix['content_hash'][:12]} "
        f"sources={stats['metrics']['sources_healthy']}/{stats['metrics']['sources_total']}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Update and validate local-llm-matrix datasets and docs.")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root directory")
    parser.add_argument("--allow-live-fetch", action="store_true", help="Fetch live data from Hugging Face & Ollama")
    parser.add_argument("--if-changed", action="store_true", help="Write only when content hash changed (default)")
    parser.add_argument("--force", action="store_true", help="Force write/refresh even if rankings are unchanged")
    parser.add_argument("--trigger", default="manual", help="Trigger label recorded in stats/history")
    parser.add_argument("--fixture-dir", type=Path, default=None, help="Offline fixture directory for tests")
    parser.add_argument("--check", action="store_true", help="Verify JSON schemas, hashes, and doc parity offline")
    args = parser.parse_args()

    root = args.root.resolve()
    if args.check:
        ok, errs = verify_repository(root)
        if not ok:
            print("MATRIX VERIFICATION FAILED:", file=sys.stderr)
            for err in errs:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print("MATRIX VERIFICATION PASSED: schemas, hashes, history, README, llms.txt, and index.html are in sync.")
        return 0

    return run_update(
        root=root,
        allow_live_fetch=args.allow_live_fetch,
        force=args.force,
        trigger=args.trigger,
        fixture_dir=args.fixture_dir.resolve() if args.fixture_dir else None,
    )


if __name__ == "__main__":
    raise SystemExit(main())
