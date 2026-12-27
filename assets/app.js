(() => {
  "use strict";

  const state = {
    matrix: null,
    stats: null,
    activeCategory: "all",
    vramFilter: "all",
    search: "",
    ollamaOnly: false,
    sortBy: "rank",
  };

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = String(v);
      else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? "" : String(v));
    }
    for (const child of children) {
      if (child === null || child === undefined || child === false) continue;
      node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    }
    return node;
  }

  function fmtDownloads(val) {
    if (!val && val !== 0) return "n/a";
    if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(1)}M`;
    if (val >= 1_000) return `${Math.round(val / 1_000)}K`;
    return String(val);
  }

  function fmtVram(model) {
    if (typeof model.estimated_vram_q4 === "number") return `~${model.estimated_vram_q4.toFixed(1)} GB`;
    if (typeof model.estimated_vram_q5 === "number") return `Q5 ~${model.estimated_vram_q5.toFixed(1)} GB`;
    return "TBD";
  }

  function fmtQuants(q) {
    if (!q || typeof q !== "object") return "—";
    const entries = Object.entries(q).map(([k, v]) => `${k.toUpperCase()}: ${Number(v).toFixed(1)} GiB`);
    return entries.length ? entries.join(" · ") : "—";
  }

  function fitsVramFilter(model, filterId) {
    if (filterId === "all") return true;
    const tier = model.vram_tier;
    if (filterId === "12gb") return tier === "12gb";
    if (filterId === "16gb") return tier === "12gb" || tier === "16gb";
    if (filterId === "24gb") return tier === "12gb" || tier === "16gb" || tier === "24gb";
    if (filterId === "32gb") return tier === "12gb" || tier === "16gb" || tier === "24gb" || tier === "32gb";
    if (filterId === "48gb_plus") return tier === "48gb_plus";
    return true;
  }

  function matchesSearch(model, query) {
    if (!query) return true;
    const hay = [
      model.name,
      model.hf_repo,
      model.gguf_repo,
      model.ollama_tag,
      model.architecture,
      model.license,
      model.notes,
      model.recommended_for,
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    return query
      .toLowerCase()
      .split(/\s+/)
      .every((term) => hay.includes(term));
  }

  function sortModels(models, sortBy) {
    const copy = [...models];
    if (sortBy === "vram") {
      copy.sort((a, b) => (a.estimated_vram_q4 ?? 999) - (b.estimated_vram_q4 ?? 999));
    } else if (sortBy === "downloads") {
      copy.sort((a, b) => (b.downloads ?? 0) - (a.downloads ?? 0));
    } else if (sortBy === "trending") {
      copy.sort((a, b) => (b.trending_score ?? 0) - (a.trending_score ?? 0));
    } else if (sortBy === "score") {
      copy.sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
    } else {
      copy.sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99));
    }
    return copy;
  }

  async function copyCommand(cmd, btn) {
    try {
      await navigator.clipboard.writeText(cmd);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = cmd;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
      } finally {
        ta.remove();
      }
    }
    const prev = btn.textContent;
    btn.textContent = "Copied";
    btn.classList.add("copied");
    window.setTimeout(() => {
      btn.textContent = prev;
      btn.classList.remove("copied");
    }, 1500);
  }

  function renderStats() {
    const host = document.getElementById("stats-grid");
    if (!host || !state.stats) return;
    const m = state.stats.metrics;
    const healthClass = m.sources_healthy === m.sources_total ? "ok" : "warn";
    const cards = [
      { label: "Ranked Entries", value: String(m.models_total), cls: "" },
      { label: "Categories", value: String(m.categories_count), cls: "" },
      { label: "Fits RTX 4090 (24GB)", value: String(m.fits_24gb_count), cls: "ok" },
      { label: "Fits RTX 5090 (32GB)", value: String(m.fits_32gb_count), cls: "ok" },
      { label: "Ollama Verified", value: String(m.ollama_verified_count), cls: "" },
      { label: "Sources Healthy", value: `${m.sources_healthy}/${m.sources_total}`, cls: healthClass },
    ];
    host.replaceChildren(
      ...cards.map((c) =>
        el("div", { class: "stat-card" }, [
          el("div", { class: "stat-label", text: c.label }),
          el("div", { class: `stat-value ${c.cls}`.trim(), text: c.value }),
        ])
      )
    );
  }

  function renderTabs() {
    const host = document.getElementById("category-tabs");
    if (!host || !state.matrix) return;
    const total = state.matrix.categories.reduce((acc, c) => acc + c.models.length, 0);
    const tabs = [
      { id: "all", label: "All Categories", count: total },
      ...state.matrix.categories.map((c) => ({
        id: c.id,
        label: c.short_label,
        count: c.models.length,
      })),
    ];
    host.replaceChildren(
      ...tabs.map((t) =>
        el(
          "button",
          {
            type: "button",
            class: "tab-btn",
            role: "tab",
            "data-category-id": t.id,
            "aria-selected": String(state.activeCategory === t.id),
            onclick: () => {
              state.activeCategory = t.id;
              renderTabs();
              renderMatrix();
            },
          },
          [t.label, el("span", { class: "tab-count", text: `(${t.count})` })]
        )
      )
    );
  }

  function buildDetailPanel(m) {
    const kvItems = [];
    const pushKv = (label, value) => {
      if (value === null || value === undefined || value === "") return;
      kvItems.push(el("dt", { text: label }));
      kvItems.push(el("dd", { text: String(value) }));
    };
    pushKv("HF Repo", m.hf_repo);
    if (m.gguf_repo && m.gguf_repo !== m.hf_repo) pushKv("GGUF Repo", m.gguf_repo);
    pushKv("GGUF Sizes", fmtQuants(m.quant_sizes_gib));
    if (m.context_length) pushKv("Max Context", Number(m.context_length).toLocaleString());
    if (m.architecture) pushKv("Architecture", m.architecture);
    if (m.license) pushKv("License", m.license);
    if (typeof m.score === "number") pushKv("Matrix Score", m.score.toFixed(1));
    if (m.last_modified) pushKv("Last Modified", String(m.last_modified).slice(0, 10));

    const links = [
      el("a", {
        href: m.hf_url,
        target: "_blank",
        rel: "noopener noreferrer",
        text: "Hugging Face",
      }),
    ];
    if (m.gguf_repo && m.gguf_repo !== m.hf_repo) {
      links.push(
        el("a", {
          href: `https://huggingface.co/${encodeURI(m.gguf_repo)}`,
          target: "_blank",
          rel: "noopener noreferrer",
          text: "GGUF Files",
        })
      );
    }
    if (m.ollama_url) {
      links.push(
        el("a", {
          href: m.ollama_url,
          target: "_blank",
          rel: "noopener noreferrer",
          text: "Ollama Page",
        })
      );
    }

    return el("details", { class: "model-details" }, [
      el("summary", { "aria-label": `Details for ${m.name}`, text: "i" }),
      el("div", { class: "detail-panel" }, [
        el("p", { text: m.notes }),
        el("dl", { class: "detail-kv" }, kvItems),
        el("div", { class: "detail-links" }, links),
      ]),
    ]);
  }

  function renderMatrix() {
    const host = document.getElementById("matrix-root");
    const countEl = document.getElementById("result-count");
    if (!host || !state.matrix) return;

    const cats = state.matrix.categories.filter(
      (c) => state.activeCategory === "all" || c.id === state.activeCategory
    );

    let shownTotal = 0;
    const sections = [];

    for (const cat of cats) {
      const filtered = sortModels(
        cat.models.filter((m) => {
          if (!fitsVramFilter(m, state.vramFilter)) return false;
          if (state.ollamaOnly && !m.ollama_verified) return false;
          if (!matchesSearch(m, state.search)) return false;
          return true;
        }),
        state.sortBy
      );

      if (!filtered.length) continue;
      shownTotal += filtered.length;

      const rows = filtered.map((m) => {
        const pullCmd = `ollama run ${m.ollama_tag}`;
        const copyBtn = el("button", {
          type: "button",
          class: "copy-btn",
          "aria-label": `Copy pull command for ${m.name}`,
          text: "Copy",
          onclick: (ev) => copyCommand(pullCmd, ev.currentTarget),
        });

        const badges = [
          el("span", { class: `badge tier-${m.vram_tier}`, text: m.recommended_for }),
        ];
        if (m.ollama_verified) badges.push(el("span", { class: "badge ollama", text: "Ollama" }));
        if (m.is_moe) badges.push(el("span", { class: "badge moe", text: "MoE" }));
        if (m.curated) badges.push(el("span", { class: "badge curated", text: "Curated" }));

        const vramCellChildren = [fmtVram(m)];
        if (typeof m.estimated_vram_q5 === "number" && typeof m.estimated_vram_q4 === "number") {
          vramCellChildren.push(el("span", { class: "vram-sub", text: `Q5 ~${m.estimated_vram_q5.toFixed(1)} GB` }));
        }

        return el("tr", { "data-model-repo": m.hf_repo, "data-vram-tier": m.vram_tier }, [
          el("td", {}, [el("span", { class: `rank-badge ${m.rank === 1 ? "top1" : ""}`.trim(), text: String(m.rank) })]),
          el("td", {}, [
            el("a", {
              class: "model-name",
              href: m.hf_url,
              target: "_blank",
              rel: "noopener noreferrer",
              text: m.name,
            }),
            el("span", { class: "repo-sub", text: m.hf_repo }),
            el("div", { class: "badges" }, badges),
          ]),
          el("td", { class: "vram-cell" }, vramCellChildren),
          el("td", { class: "num-cell", text: fmtDownloads(m.downloads) }),
          el("td", { class: "num-cell", text: m.trending_score ? String(m.trending_score) : "—" }),
          el("td", {}, [
            el("div", { class: "cmd-wrap" }, [
              el("code", { class: "cmd-code", title: pullCmd, text: m.ollama_tag }),
              copyBtn,
            ]),
          ]),
          el("td", {}, [buildDetailPanel(m)]),
        ]);
      });

      sections.push(
        el("section", { class: "cat-section", "data-cat-section": cat.id }, [
          el("h2", { text: cat.label }),
          el("p", { class: "cat-desc", text: cat.description }),
          el("div", { class: "table-wrap" }, [
            el("table", {}, [
              el("thead", {}, [
                el("tr", {}, [
                  el("th", { text: "#" }),
                  el("th", { text: "Model" }),
                  el("th", { text: "Est. VRAM (Q4)" }),
                  el("th", { text: "Downloads" }),
                  el("th", { text: "Trend" }),
                  el("th", { text: "Ollama / HF Pull" }),
                  el("th", { text: "Info" }),
                ]),
              ]),
              el("tbody", {}, rows),
            ]),
          ]),
        ])
      );
    }

    if (countEl) {
      countEl.textContent = `Showing ${shownTotal} model${shownTotal === 1 ? "" : "s"} across ${sections.length} categor${sections.length === 1 ? "y" : "ies"}`;
    }

    if (!sections.length) {
      host.replaceChildren(
        el("div", { class: "empty-state" }, [
          el("p", { text: "No models match your active filters." }),
          el("button", { type: "button", class: "clear-btn", text: "Reset Filters", onclick: resetFilters }),
        ])
      );
      return;
    }

    host.replaceChildren(...sections);
  }

  function renderHealthAndMethodology() {
    const healthList = document.getElementById("source-health-list");
    if (healthList && state.matrix) {
      healthList.replaceChildren(
        ...state.matrix.source_health.map((s) =>
          el("li", { class: "health-item" }, [
            el("a", { href: s.url, target: "_blank", rel: "noopener noreferrer", text: s.name }),
            el("span", {
              class: `status-chip ${s.ok ? "ok" : "err"}`,
              text: s.ok ? `HTTP ${s.status_code} · ${s.latency_ms}ms` : s.error || `HTTP ${s.status_code}`,
            }),
          ])
        )
      );
    }

    const methList = document.getElementById("methodology-list");
    if (methList && state.matrix && state.matrix.methodology) {
      const m = state.matrix.methodology;
      methList.replaceChildren(
        el("li", { text: m.ranking_formula }),
        el("li", { text: m.vram_estimation }),
        el("li", { text: m.deduplication })
      );
    }
  }

  function resetFilters() {
    state.activeCategory = "all";
    state.vramFilter = "all";
    state.search = "";
    state.ollamaOnly = false;
    state.sortBy = "rank";

    const searchEl = document.getElementById("search-input");
    const ollamaEl = document.getElementById("ollama-only");
    const sortEl = document.getElementById("sort-select");
    if (searchEl) searchEl.value = "";
    if (ollamaEl) ollamaEl.checked = false;
    if (sortEl) sortEl.value = "rank";
    document.querySelectorAll("[data-vram-filter]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(btn.getAttribute("data-vram-filter") === "all"));
    });
    renderTabs();
    renderMatrix();
  }

  function wireControls() {
    const searchEl = document.getElementById("search-input");
    if (searchEl) {
      searchEl.addEventListener("input", (ev) => {
        state.search = ev.target.value.trim();
        renderMatrix();
      });
    }
    const ollamaEl = document.getElementById("ollama-only");
    if (ollamaEl) {
      ollamaEl.addEventListener("change", (ev) => {
        state.ollamaOnly = Boolean(ev.target.checked);
        renderMatrix();
      });
    }
    const sortEl = document.getElementById("sort-select");
    if (sortEl) {
      sortEl.addEventListener("change", (ev) => {
        state.sortBy = ev.target.value;
        renderMatrix();
      });
    }
    const resetBtn = document.getElementById("reset-filters-btn");
    if (resetBtn) {
      resetBtn.addEventListener("click", resetFilters);
    }
    document.querySelectorAll("[data-vram-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = btn.getAttribute("data-vram-filter") || "all";
        state.vramFilter = val;
        document.querySelectorAll("[data-vram-filter]").forEach((other) => {
          other.setAttribute("aria-pressed", String(other === btn));
        });
        renderMatrix();
      });
    });
  }

  async function init() {
    wireControls();
    try {
      const [matrixRes, statsRes] = await Promise.all([
        fetch("data/matrix.json", { cache: "no-store" }),
        fetch("data/stats.json", { cache: "no-store" }),
      ]);
      if (!matrixRes.ok || !statsRes.ok) {
        throw new Error(`HTTP ${matrixRes.status}/${statsRes.status}`);
      }
      state.matrix = await matrixRes.json();
      state.stats = await statsRes.json();

      const updatedEl = document.getElementById("last-updated-text");
      if (updatedEl) updatedEl.textContent = state.matrix.last_updated;
      const hashEl = document.getElementById("content-hash-text");
      if (hashEl) hashEl.textContent = state.matrix.content_hash.slice(0, 12);

      const fallback = document.getElementById("static-fallback");
      if (fallback) fallback.hidden = true;

      renderStats();
      renderTabs();
      renderMatrix();
      renderHealthAndMethodology();
    } catch (err) {
      const banner = document.getElementById("error-banner");
      if (banner) {
        banner.hidden = false;
        banner.textContent = `Live JSON hydration failed (${err.message}). Showing static snapshot below.`;
      }
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
