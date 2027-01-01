# Local LLM Matrix for Home Gaming PCs

[![CI](https://github.com/maximusmaximus/local-llm-matrix/actions/workflows/ci.yml/badge.svg)](https://github.com/maximusmaximus/local-llm-matrix/actions/workflows/ci.yml)
[![Deploy GitHub Pages](https://github.com/maximusmaximus/local-llm-matrix/actions/workflows/pages.yml/badge.svg)](https://github.com/maximusmaximus/local-llm-matrix/actions/workflows/pages.yml)
[![Scheduled Matrix Update](https://github.com/maximusmaximus/local-llm-matrix/actions/workflows/scheduled-update.yml/badge.svg)](https://github.com/maximusmaximus/local-llm-matrix/actions/workflows/scheduled-update.yml)

**Last Updated:** 2027-01-01

Up-to-date guide and automated matrix for running the latest open-weight LLMs on high-end home gaming computers (primarily **NVIDIA RTX 4090 24GB** and **RTX 5090 32GB**, plus compact dual-use and MoE-offload tiers).

See the **[interactive GitHub Pages site](https://maximusmaximus.github.io/local-llm-matrix/)** for full Top 10 rankings, VRAM filtering, search, copyable Ollama commands, exact GGUF shard sizes, and expandable details.

## Live Matrix Snapshot

<!-- MATRIX:START -->
> **Live Snapshot:** `2027-01-01` · `70` ranked entries across `7` categories · `55` fit RTX 4090 (24 GB) · `57` fit RTX 5090 (32 GB) · Sources healthy: `6/6` · Hash: `33c6f067f6d4`

### General / Chat

| # | Model | Est. VRAM (Q4) | Tier | Downloads | Pull / Repo |
| :-: | --- | :-: | :-: | :-: | --- |
| 1 | [Qwen4 35B A3B](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) | ~37.7 GB | `48GB+ MoE Offload` | 52.2M | `qwen4:35b-a3b` |
| 2 | [Inkling 2 Mini](https://huggingface.co/unsloth/Inkling-2-Mini-GGUF) | ~18.8 GB | `24GB` | 9.0M | `hf.co/unsloth/Inkling-2-Mini-GGUF:Q4_K_M` |
| 3 | [Muse Glimmer 1.5 30B](https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF) | ~20.0 GB | `24GB` | 4.8M | `hf.co/unsloth/Muse-Glimmer-1.5-30B-GGUF:IQ4_XS` |
| 4 | [Gemma 4 31B Persona Voice](https://huggingface.co/ego-ai/Gemma-4-31B-Persona-Voice-GGUF) | ~20.4 GB | `24GB` | 22.6M | `hf.co/ego-ai/Gemma-4-31B-Persona-Voice-GGUF:Q4_K_M` |
| 5 | [Qwen3.8 Flash Next](https://huggingface.co/unsloth/Qwen3.8-Flash-Next-GGUF) | ~101.8 GB | `48GB+ / Multi-GPU` | 9.9M | `qwen3.8-flash-next` |

### Coding / Agents

| # | Model | Est. VRAM (Q4) | Tier | Downloads | Pull / Repo |
| :-: | --- | :-: | :-: | :-: | --- |
| 1 | [Qwen3.8 27B](https://huggingface.co/Qwen/Qwen3.8-27B) | ~19.1 GB | `24GB` | 7.8M | `qwen3.8:27b` |
| 2 | [Qwen3.8 27B TURBO Fable Cold Fusion 735 882 Heretic Uncensored](https://huggingface.co/DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-NEO-CODER-MAX-MTP-GGUF) | ~20.5 GB | `24GB` | 3.3M | `hf.co/DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-NEO-CODER-MAX-MTP-GGUF:Q4_K_M` |
| 3 | [Qwen4 35B A3B Fable 5 Coding Distilled](https://huggingface.co/banyohavlusu23/Qwen4-35B-A3B-Fable-5-Coding-Distilled-GGUF) | ~23.7 GB | `24GB` | 1.1M | `hf.co/banyohavlusu23/Qwen4-35B-A3B-Fable-5-Coding-Distilled-GGUF:Q4_K_M` |
| 4 | [Qwen3 Coder 30B A3B Instruct](https://huggingface.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF) | ~20.3 GB | `24GB` | 856K | `qwen3-coder:30b` |
| 5 | [Qwen2.5 Coder 7B Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF) | ~6.3 GB | `<=12GB` | 611K | `qwen2.5-coder:7b` |

### Uncensored / Abliterated

| # | Model | Est. VRAM (Q4) | Tier | Downloads | Pull / Repo |
| :-: | --- | :-: | :-: | :-: | --- |
| 1 | [Qwen4 35B A3B Uncensored](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF) | ~39.9 GB | `48GB+ MoE Offload` | 22.1M | `hf.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF:Q4_K_M` |
| 2 | [Muse Glimmer 1.5 30B Uncensored](https://huggingface.co/AtomicChat/Muse-Glimmer-1.5-30B-Uncensored-GGUF) | ~22.2 GB | `24GB` | 5.7M | `hf.co/AtomicChat/Muse-Glimmer-1.5-30B-Uncensored-GGUF:Q4_K_M` |
| 3 | [Qwen3.8 27B TURBO Fable Cold Fusion 735 882 Heretic Uncensored](https://huggingface.co/DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-NEO-CODER-MAX-MTP-GGUF) | ~20.5 GB | `24GB` | 3.3M | `hf.co/DavidAU/Qwen3.8-27B-TURBO-Fable-Cold-Fusion-735-882-Heretic-Uncensored-NEO-CODER-MAX-MTP-GGUF:Q4_K_M` |
| 4 | [Inkling 2 Mini Uncensored](https://huggingface.co/AtomicChat/Inkling-2-Mini-Uncensored-GGUF) | ~18.4 GB | `24GB` | 7.0M | `hf.co/AtomicChat/Inkling-2-Mini-Uncensored-GGUF:IQ4_XS` |
| 5 | [Qwen3.6 35B A3B Uncensored HauhauCS Aggressive](https://huggingface.co/HauhauCS/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive) | ~23.7 GB | `24GB` | 1.9M | `hf.co/HauhauCS/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive:Q4_K_M` |

### Reasoning

| # | Model | Est. VRAM (Q4) | Tier | Downloads | Pull / Repo |
| :-: | --- | :-: | :-: | :-: | --- |
| 1 | [Qwen3.8 27B Turbo Brilliance 50X Reasoning Instruct](https://huggingface.co/DavidAU/Qwen3.8-27B-Turbo-Brilliance-50X-Reasoning-Instruct-NEO-MAX-MTP-GGUF) | ~19.1 GB | `24GB` | 1.4M | `hf.co/DavidAU/Qwen3.8-27B-Turbo-Brilliance-50X-Reasoning-Instruct-NEO-MAX-MTP-GGUF:Q4_K_M` |
| 2 | [DeepSeek R1 Distill Qwen 1.5B](https://huggingface.co/unsloth/DeepSeek-R1-Distill-Qwen-1.5B-GGUF) | ~2.7 GB | `<=12GB` | 239K | `deepseek-r1:1.5b` |
| 3 | [ThinkingCap Qwen3.8 27B](https://huggingface.co/bottlecapai/ThinkingCap-Qwen3.8-27B-GGUF) | ~19.9 GB | `24GB` | 1.2M | `hf.co/bottlecapai/ThinkingCap-Qwen3.8-27B-GGUF:Q4_K_M` |
| 4 | [Qwen3.6 40B Claude 4.6 Opus Deckard Heretic Uncensored Thinking](https://huggingface.co/DavidAU/Qwen3.6-40B-Claude-4.6-Opus-Deckard-Heretic-Uncensored-Thinking-NEO-CODE-Di-IMatrix-MAX-GGUF) | ~26.8 GB | `32GB` | 150K | `hf.co/DavidAU/Qwen3.6-40B-Claude-4.6-Opus-Deckard-Heretic-Uncensored-Thinking-NEO-CODE-Di-IMatrix-MAX-GGUF:Q4_K_M` |
| 5 | [DeepSeek R1 Distill Qwen 14B](https://huggingface.co/unsloth/DeepSeek-R1-Distill-Qwen-14B-GGUF) | ~10.6 GB | `<=12GB` | 217K | `deepseek-r1:14b` |

### Multimodal / Vision

| # | Model | Est. VRAM (Q4) | Tier | Downloads | Pull / Repo |
| :-: | --- | :-: | :-: | :-: | --- |
| 1 | [Qwen4 35B A3B](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) | ~37.7 GB | `48GB+ MoE Offload` | 52.2M | `qwen4:35b-a3b` |
| 2 | [Inkling 2 Mini](https://huggingface.co/unsloth/Inkling-2-Mini-GGUF) | ~18.8 GB | `24GB` | 9.0M | `hf.co/unsloth/Inkling-2-Mini-GGUF:Q4_K_M` |
| 3 | [Muse Glimmer 1.5 30B](https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF) | ~20.0 GB | `24GB` | 4.8M | `hf.co/unsloth/Muse-Glimmer-1.5-30B-GGUF:IQ4_XS` |
| 4 | [Qwen3.8 Flash Next](https://huggingface.co/unsloth/Qwen3.8-Flash-Next-GGUF) | ~101.8 GB | `48GB+ / Multi-GPU` | 9.9M | `qwen3.8-flash-next` |
| 5 | [gemma 4 26B A4B it](https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF) | ~19.6 GB | `24GB` | 4.3M | `gemma4:26b` |

### Efficient / Small

| # | Model | Est. VRAM (Q4) | Tier | Downloads | Pull / Repo |
| :-: | --- | :-: | :-: | :-: | --- |
| 1 | [Ornith 1.5 9B](https://huggingface.co/ornith-ai/Ornith-1.5-9B-GGUF) | ~7.4 GB | `<=12GB` | 5.8M | `hf.co/ornith-ai/Ornith-1.5-9B-GGUF:Q4_K_M` |
| 2 | [Qwen3.5 9B](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF) | ~8.2 GB | `<=12GB` | 4.9M | `hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M` |
| 3 | [Qwen3.5 4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) | ~5.0 GB | `<=12GB` | 3.1M | `hf.co/unsloth/Qwen3.5-4B-GGUF:Q4_K_M` |
| 4 | [gemma 4 E4B it](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF) | ~7.5 GB | `<=12GB` | 1.5M | `hf.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M` |
| 5 | [Qwen3 4B](https://huggingface.co/Qwen/Qwen3-4B-GGUF) | ~4.1 GB | `<=12GB` | 1.9M | `qwen3:4b` |

### Roleplay / Creative

| # | Model | Est. VRAM (Q4) | Tier | Downloads | Pull / Repo |
| :-: | --- | :-: | :-: | :-: | --- |
| 1 | [Qwen4 35B A3B RP Uncensored](https://huggingface.co/master-is-six/Qwen4-35B-A3B-RP-Uncensored-GGUF) | ~38.6 GB | `48GB+ MoE Offload` | 733K | `hf.co/master-is-six/Qwen4-35B-A3B-RP-Uncensored-GGUF:Q4_K_M` |
| 2 | [Qwen3.8 Flash Next REAP Pruned Abliterated ZH Writing RP V2](https://huggingface.co/FangZhangTNS/Qwen3.8-Flash-Next-REAP-Pruned-Abliterated-ZH-Writing-RP-V2-GGUF) | ~73.3 GB | `48GB+ / Multi-GPU` | 447K | `hf.co/FangZhangTNS/Qwen3.8-Flash-Next-REAP-Pruned-Abliterated-ZH-Writing-RP-V2-GGUF:IQ4_XS` |
| 3 | [Qwen4 35B A3B Pruned Abliterated ZH Writing RP](https://huggingface.co/FangZhangTNS/Qwen4-35B-A3B-Pruned-Abliterated-ZH-Writing-RP-GGUF) | ~17.3 GB | `24GB` | 153K | `hf.co/FangZhangTNS/Qwen4-35B-A3B-Pruned-Abliterated-ZH-Writing-RP-GGUF:Q4_K_M` |
| 4 | [gemma 4 Ortenzya The Creative Wordsmith 31B it uncensored heretic](https://huggingface.co/llmfan46/gemma-4-Ortenzya-The-Creative-Wordsmith-31B-it-uncensored-heretic-GGUF) | ~21.5 GB | `24GB` | 60K | `hf.co/llmfan46/gemma-4-Ortenzya-The-Creative-Wordsmith-31B-it-uncensored-heretic-GGUF:Q4_K_M` |
| 5 | [Qwen3.5 9B RP Uncensored](https://huggingface.co/master-is-six/Qwen3.5-9B-RP-Uncensored-GGUF) | ~8.3 GB | `<=12GB` | 92K | `hf.co/master-is-six/Qwen3.5-9B-RP-Uncensored-GGUF:Q4_K_M` |

_Showing Top 5 per category above. See the [interactive GitHub Pages site](https://maximusmaximus.github.io/local-llm-matrix/) or [`data/matrix.json`](data/matrix.json) for full Top 10 rankings, exact GGUF shard sizes, and expandable details._
<!-- MATRIX:END -->

## Data for Agents

Other agents and scripts can pull live, schema-validated JSON feeds directly from GitHub Pages:

- `https://maximusmaximus.github.io/local-llm-matrix/data/latest_models.json` — Backward-compatible flat list of top ranked models with Ollama tags, HF repos, VRAM estimates, and metadata.
- `https://maximusmaximus.github.io/local-llm-matrix/data/matrix.json` — Full category-grouped Top 10 rankings, source health telemetry, VRAM tiers, and methodology.
- `https://maximusmaximus.github.io/local-llm-matrix/data/stats.json` — Lightweight health, count, and SHA-256 content-hash check.
- `https://maximusmaximus.github.io/local-llm-matrix/data/history.json` — Rolling log of the last 60 updates and ranking diffs.
- `https://maximusmaximus.github.io/local-llm-matrix/llms.txt` — Concise plain-text summary formatted for LLM agents.

## Best Practices

- **VRAM is king**: Use quantized GGUF models (prefer `Q4_K_M` or `Q5_K_M` for size/quality balance). Exact VRAM estimates here sum sharded GGUF file sizes (ignoring draft/MTP auxiliary files) plus runtime and KV-cache overhead.
- **Tools**: Ollama (CLI/API and agents), LM Studio (GUI), `llama.cpp` (maximum CUDA control).
- **Finding models**: Hugging Face Hub GGUF rankings, Ollama library, Aliteq VRAM tiers, and `commentllm.com` / `reviewai.net` / `abliterator.ai` for uncensored/abliterated builds.
- **Running**: Prefer full GPU offload. For sparse MoE models exceeding VRAM, offload experts to 64GB+ system RAM. Close other GPU apps and monitor with `nvidia-smi`.
- **Dual use (gaming + LLM)**: Unload active LLMs before gaming sessions to reclaim full VRAM and frame pacing.

## CI/CD Pipeline & Tests

| Workflow | Purpose |
| --- | --- |
| `.github/workflows/ci.yml` | Security scan, Draft 2020-12 JSON Schema & doc-parity check, unit tests, static site build, HTTP smoke tests, and Playwright E2E tests (desktop + mobile). |
| `.github/workflows/scheduled-update.yml` | Runs twice daily (`04:23` & `16:23` UTC) plus manual dispatch. Pulls fresh HF/Ollama/guide data, runs full CI + E2E verification on a PR branch, squash-merges on pass, deploys GitHub Pages (with drift self-healing), and verifies live CDN endpoints. |
| `.github/workflows/pages.yml` | Builds minimal `_site/` artifact (no tests/scripts shipped), deploys to GitHub Pages with retry backoff, and runs `scripts/smoke_live_pages.py` against the live URL. |

### Run Locally

```bash
python -m pip install -r requirements-e2e.txt
python -m playwright install chromium

# Refresh data from live Hugging Face & Ollama APIs
python scripts/update_matrix.py --root . --allow-live-fetch --if-changed --trigger manual

# Validate security, schemas, hashes, and doc parity
python scripts/security_scan.py --root .
python scripts/update_matrix.py --root . --check

# Build static artifact and run unit + smoke + E2E tests
python scripts/build_site.py --root . --out _site
pytest -v
```

Contributions and curated anchor suggestions in `sources.json` are welcome via PRs.
