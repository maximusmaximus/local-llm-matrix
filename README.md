# Local LLM Matrix for Home Gaming PCs

**Last Updated:** 2026-12-27

Up-to-date guide and matrix for running the latest open-weight LLMs on high-end home gaming computers (primarily NVIDIA RTX 4090 24GB and RTX 5090 32GB).

## Best Practices

- **VRAM is king**: Use quantized GGUF models (prefer Q4_K_M or Q5_K_M for balance of size/quality). Rule of thumb: ~0.6 GB per billion parameters at Q4 + KV cache for context + overhead.
- **Tools**: Ollama (easiest for CLI/API and agents), LM Studio (GUI), llama.cpp (maximum control and CUDA).
- **Finding models**: Hugging Face (sort by downloads/trending, look for GGUF), Ollama library, Aliteq VRAM guides, abliterator.ai / commentllm.com for uncensored/abliterated (refusal-removed / "obliterated").
- **Running**: Prefer full model on GPU. For MoE, offload experts to system RAM if needed (recommend 64GB+ system RAM). Close other GPU applications. Monitor with `nvidia-smi`. Start with shorter context and increase.
- **Dual use (gaming + LLM)**: Models must fit in VRAM with headroom; unload LLM before gaming sessions for best performance.

See the [GitHub Pages site](https://maximusmaximus.github.io/local-llm-matrix/) for the interactive matrix, top 10 lists, and expandable details.

## Data for Agents

Other agents can pull the latest recommended models from:
- `data/latest_models.json` — Flat list of top chosen models with Ollama tags, HF links, VRAM estimates.

## Categories

- General / Chat
- Coding / Agents
- Uncensored / Abliterated (obliterated)
- Reasoning
- Multimodal / Vision
- Efficient / Small
- Roleplay / Creative

## Sources

- Aliteq.com VRAM tiers (Dec 2026)
- Hugging Face model cards and download stats
- Ollama library
- commentllm.com, reviewai.net, abliterator.ai for uncensored/abliterated rankings
- localai.computer and other 2026 local LLM guides

Contributions and updates welcome via PRs.
