#!/usr/bin/env python3
"""
smoke_live_pages.py — Post-deploy smoke verifier for live GitHub Pages.

Polls `data/stats.json` (cache-busted) until the live CDN matches the expected
`generated_at` and `content_hash`, then checks all core endpoints (`index.html`,
`data/latest_models.json`, `data/matrix.json`, `assets/app.js`, `assets/styles.css`,
`llms.txt`) for HTTP 200, non-empty bodies, valid JSON, and hash parity.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from typing import Dict, List, Tuple

USER_AGENT = "local-llm-matrix-cd-smoke/1.0"


def fetch(url: str, timeout: float = 12.0) -> Tuple[int, bytes, str]:
    req = urllib.request.Request(
        url,
        headers={"Cache-Control": "no-cache", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return getattr(resp, "status", 200), resp.read(), resp.headers.get("Content-Type", "")


def wait_for_expected_version(
    base_url: str,
    expected_at: str,
    expected_hash: str,
    attempts: int,
    interval_sec: int,
) -> bool:
    stats_url = f"{base_url.rstrip('/')}/data/stats.json"
    for attempt in range(1, attempts + 1):
        cb_url = f"{stats_url}?cb={int(time.time())}-{attempt}"
        try:
            status, body, _ct = fetch(cb_url)
            if status == 200:
                data = json.loads(body.decode("utf-8"))
                live_at = data.get("generated_at", "")
                live_hash = data.get("content_hash", "")
                if live_at == expected_at and live_hash == expected_hash:
                    print(f"LIVE VERSION VERIFIED (attempt {attempt}): {live_at} hash={live_hash[:12]}")
                    return True
                print(f"Attempt {attempt}/{attempts}: CDN serving {live_at} ({live_hash[:12]}), waiting for {expected_at}...")
        except Exception as exc:
            print(f"Attempt {attempt}/{attempts}: probe error ({type(exc).__name__}: {exc})")
        if attempt < attempts:
            time.sleep(interval_sec)
    return False


def verify_endpoints(base_url: str, expected_hash: str) -> List[str]:
    root = base_url.rstrip("/")
    cb = int(time.time())
    checks = [
        ("index.html", f"{root}/?cb={cb}", "text/html"),
        ("latest_models.json", f"{root}/data/latest_models.json?cb={cb}", "json"),
        ("matrix.json", f"{root}/data/matrix.json?cb={cb}", "json"),
        ("stats.json", f"{root}/data/stats.json?cb={cb}", "json"),
        ("history.json", f"{root}/data/history.json?cb={cb}", "json"),
        ("llms.txt", f"{root}/llms.txt?cb={cb}", "text"),
        ("app.js", f"{root}/assets/app.js?cb={cb}", "javascript"),
        ("styles.css", f"{root}/assets/styles.css?cb={cb}", "css"),
    ]
    errors: List[str] = []
    for label, url, expected_ct in checks:
        try:
            status, body, ct = fetch(url)
            if status != 200:
                errors.append(f"{label}: HTTP {status}")
                continue
            if len(body) < 16:
                errors.append(f"{label}: unexpectedly tiny body ({len(body)} bytes)")
                continue
            if expected_ct not in ct.lower() and not (expected_ct == "javascript" and "js" in ct.lower()):
                errors.append(f"{label}: unexpected Content-Type '{ct}'")
            if expected_ct == "json":
                parsed = json.loads(body.decode("utf-8"))
                if label in {"latest_models.json", "matrix.json", "stats.json"} and expected_hash:
                    if parsed.get("content_hash") != expected_hash:
                        errors.append(f"{label}: hash mismatch ({str(parsed.get('content_hash'))[:12]} != {expected_hash[:12]})")
            elif label == "index.html":
                html_text = body.decode("utf-8")
                if "Local LLM Matrix" not in html_text or "assets/app.js" not in html_text:
                    errors.append("index.html: missing expected app markers")
            print(f"OK {label}: HTTP {status} ({len(body)} bytes, {ct})")
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__}: {exc}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify live GitHub Pages deployment.")
    parser.add_argument("--base-url", required=True, help="Live GitHub Pages base URL")
    parser.add_argument("--expected-generated-at", default="", help="Expected generated_at ISO timestamp")
    parser.add_argument("--expected-hash", default="", help="Expected content_hash SHA-256")
    parser.add_argument("--attempts", type=int, default=12, help="Polling attempts for CDN propagation")
    parser.add_argument("--interval-sec", type=int, default=10, help="Seconds between CDN polls")
    parser.add_argument("--warn-only-on-propagation", action="store_true", help="Warn instead of fail if CDN lags after attempts")
    args = parser.parse_args()

    matched = True
    if args.expected_generated_at and args.expected_hash:
        matched = wait_for_expected_version(
            args.base_url,
            args.expected_generated_at,
            args.expected_hash,
            args.attempts,
            args.interval_sec,
        )

    errors = verify_endpoints(args.base_url, args.expected_hash if matched else "")
    if errors:
        print("LIVE PAGES SMOKE FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if not matched:
        msg = f"Live Pages CDN did not reflect {args.expected_generated_at} within {args.attempts * args.interval_sec}s; next scheduled run will self-heal."
        if args.warn_only_on_propagation:
            print(f"::warning::{msg}")
            return 0
        print(f"ERROR: {msg}", file=sys.stderr)
        return 1

    print("LIVE PAGES SMOKE PASSED: all endpoints healthy and up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
