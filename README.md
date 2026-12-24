# SPINE: Hierarchical Graph Memory for Long-Horizon AI Agents

> Read this in: [English](README.md) · [Русский](README_RU.md)

![CI](https://github.com/Scrimal/SPINE-Memory/actions/workflows/ci.yml/badge.svg)
![PyPI](https://img.shields.io/pypi/v/spine-memory.svg)
![Python](https://img.shields.io/pypi/pyversions/spine-memory.svg)
![License](https://img.shields.io/github/license/Scrimal/SPINE-Memory.svg)

**SPINE** is a lightweight Markdown- and YAML-based cognitive memory framework
that gives LLM agents persistent, scalable, low-latency long-term memory without
heavy vector-database overhead.

A demo corpus of **6 structured memory nodes** exercises the full format, with
schema integrity enforced by deterministic, stdlib-only CI checks.

> Your IDE remembers **WHAT** is in the file. SPINE remembers **WHY** it's there — with receipts.

**The one thing SPINE does differently:** memory lives in plain Markdown files
inside your repo, so it is **not tied to any agent or model**. Switch agents,
switch models — the knowledge stays. It is diffed, reviewed and rolled back in a
pull request exactly like code.

- **Agent- & model-agnostic** — no per-agent memory silo; the graph is a
  portable, git-native asset.
- **Reviewable as code** — `git diff`, `grep`, PR review, rollback; no black box.
- **Deterministic guardrails** — schema and quality checks are plain Python
  (zero model tokens), reproducible in CI.

---

## SPINE in 60 seconds

**Dev / IDE.** Your coding agent spots a `sleep(200)` in a retry loop and reaches
to "clean it up". It runs `git blame`, finds the commit, then asks SPINE. SPINE
returns a post-mortem node: *"2026-03 rate-limit incident — the API returns 429
if we retry faster than 200 ms."* The agent leaves the line alone. No 3 AM page.

**Long-horizon agent.** An agent running many sessions across months needs a
decision from three months ago. It walks the funnel — `impulse` (2 lines) →
`summary` (5 sentences) → `cleaned_data` → `source_base` — loading a short
summary first instead of the whole corpus.

---

## The Problem

Standard flat RAG degrades as a knowledge base grows past a few hundred documents:

- **Context bloat & token cost** — full raw chunks exhaust context windows with
  logs, formatting noise, and boilerplate.
- **Loss of causality & chronology** — vector similarity misses temporal order
  (`roots -> after`) and high-level thematic grouping.
- **Destructive compression** — summarization discards original data, blocking
  forensic lookups and future fine-tuning.
- **Memory rot & hallucination** — without periodic consolidation and schema
  validation, agent memory accumulates noise.

---

## Core Architecture

SPINE organizes memory into a **3-tier cognitive topology** modeled after
biological neural organization:

```
[ Tier 1: Domains — macro-areas ]
              │
              ▼
[ Tier 2: Constellations — thematic clusters, 5–20 nodes ]
              │
              ▼
[ Tier 3: SPINE Nodes — atomic memory units, ~5k chars each ]
```

### Key mechanisms

1. **Deterministic ingestion & chunking.** Raw logs are pre-processed by
   deterministic Python scripts into ~5,000-char Markdown chunks *before* touching
   an LLM — cutting ingestion token cost and semantic load.
2. **Multi-layer progressive disclosure** (`Constellation` → `Impulse` →
   `Summary` → `Cleaned` → `Raw`). The agent walks a relevance funnel instead of
   loading raw chunks upfront:
   - **Routing & scent** — filter by domain/constellation, scan 1–2-line
     **impulses** and **anchors** inside candidate clusters.
   - **Synthesis** — read the 3–5-sentence **summary** to confirm relevance.
   - **Precision context** — load artifact-free **cleaned data**.
   - **Lossless basement** — preserve the untouched original in **source_base**
     (≥70% byte ratio) for forensic drill-down and future LoRA/QLoRA fine-tuning.
3. **Multi-dimensional navigation & salience.**
   - Chronological chains: `roots` → `after` with typed relations
     (`:continuation`, `:genesis`, `:contrast`, …).
   - Typed `semantic_links` + a compiled `reverse_index.json` for bidirectional
     traversal without mutating existing YAML.
   - `strategic_weight` (0.0–1.0) marks salience; a temporal decay
     (`night_daemon`) cools nodes that go unaccessed, without dead links.
4. **Deterministic guardrails.** `_critic_check.py` and
   `_quality_audit.py` enforce structure, length caps (`IMPULSE <= 2 lines`,
   `SUMMARY <= 5 sentences`), anchor canon compliance, and `SOURCE_BASE >= 70%`
   byte retention via instant bash/Python checks — no LLM-vs-LLM critic loops.
5. **Hybrid compute routing.** Designed for constrained edge hardware: local
   embeddings on a Linux GPU, lightweight API models for routine extraction,
   frontier models reserved strictly for deep synthesis.

> Full internal architecture: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

---

## Dev Overlay: memory *around* code

SPINE is not a symbol index — LSP, Tree-sitter and `ripgrep` already own that.
SPINE stores **intent**: why a decision was made, what broke, what traps exist.
One node type, four kinds, bound to code with a pointer to Git (not a copy of
the source):

```yaml
kind: adr | postmortem | gotcha | contract
repo_ref: {path, commit, lines}
code_refs: ["src/auth/jwt.py::verify_token@a1b2c3d"]
status: active | superseded | historical   # facts don't decay, they get superseded
```

Dev tools:

- `spine_for_file(filepath)` — ADR / post-mortem / gotcha for a code file
- `spine_preflight --files ...` — what you might break *before* you change it
- `_git_hook.py --kind ...` — scaffold a memory node from a merged PR
  (memory fills itself as a byproduct of normal work)

### Auto-show notes (pi extension)

Agents consult file history before an edit on their own in only ~11% of cases
(projectmem measurement), so notes must be shown automatically. The pi
extension catches `write`/`edit` of a file `P`, runs the shared command
`spine preflight --files P --quiet`, and injects the impulses of linked nodes
into context:

```bash
cp extensions/pi/spine-context.ts ~/.pi/agent/extensions/spine-context.ts
pip install spine-memory   # provides the `spine` CLI
```

Then restart pi (or `/reload`). `spine preflight` is the shared,
agent-agnostic piece; adapters for other agents come only after the
measurement shows benefit in the primary pairing (pi + DeepSeek).

---

## Graph scale & metrics

| Metric | Value |
| :--- | :--- |
| Demo corpus | 6 nodes (KEDR_001..006) |
| YAML validity — demo | 100% (6/6 PASS), enforced by `critic_check` |
| Chunk granularity | ~5,000 chars |
| Retrieval strategy | progressive disclosure |

---

## Human-Readable & Obsidian-Ready

Memory is plain Markdown in Git — open it in Obsidian, `grep` it, `diff` it,
read it with your own eyes. No black box, no "trust me, the vector said so".

The agent writes memory directly into files; the server only reads. There is
no version/hash check on write: two parallel sessions editing the same node
can overwrite each other. Don't run two write sessions on one graph at once.

---

## Batch Ingestion & Staging Workflow

```mermaid
flowchart LR
    A[Raw Chunk] --> B[Temp Staging]
    B --> C{Critic}
    C -- PASS --> D[Atomic Commit]
    C -- FAIL --> B
    D --> E[Context Compaction<br/>every 5 nodes]
    E --> F[Next Chunk]
```

The agent writes each node draft into a temporary buffer (`TEMP`), runs
`_critic_check.py` on it, resolves boundary cases on its own with bounded
discretion (e.g. a short source chunk, or a decimal point miscounted as a
sentence terminator) without looping in self-criticism, and only then atomically
commits the valid node into the production graph. Every 5 nodes the heavy
context is compacted into lightweight snapshots.

This staging discipline keeps validation deterministic: the only model tokens
spent are on the final write, never on quality checks.

---

## Repository structure

```
.
├── pyproject.toml             # pip package (zero required deps)
├── README.md
├── README_RU.md
├── SKILL.md                   # agent skill (Pi, Claude Code, Cursor)
├── requirements.txt           # optional deps (fastmcp, tiktoken)
├── methodology/
│   ├── SPINE_METHODOLOGY.md      # format spec (RU)
│   └── SPINE_METHODOLOGY_EN.md   # format spec (EN)
├── raw/
│   ├── U001.md                # raw chunk #1
│   ├── U002.md                # raw chunk #2
│   └── U003.md                # raw chunk #3
├── nodes/
│   ├── KEDR_001.md            # processed node (domain «Связь»)
│   ├── KEDR_002.md            # processed node (domain «Карта»)
│   └── KEDR_003.md            # processed node (domain «Тайны_Груза»)
├── anchors/
│   └── anchor_dump.json       # anchor canon for the demo graph
└── tools/                     # validation & traversal utilities
    ├── cli.py                 # spine CLI entry point
    ├── _node_io.py            # canonical node reader/writer
    ├── _critic_check.py
    ├── _check_anchors.py
    ├── _crosslink.py
    ├── _wander.py
    ├── _quality_audit.py
    ├── _build_index.py        # rebuild reverse_index + anchor canon (recursive + cache.json)
    ├── _embed_links.py        # import precomputed embedding links
    ├── spine_preflight.py     # context radar for changed files
    ├── _git_hook.py           # PR -> node scaffold
    ├── night_daemon.py        # nightly consolidation + self-audit
    ├── mcp_server.py          # MCP server (FastMCP)
    └── benchmark_tokens.py    # token savings benchmark
```

The demo corpus (`KEDR_001..006`) is written in **Russian** to verify Cyrillic
tokenization and semantic anchors. All tools and the schema are
language-agnostic. The full story is told as a longread in
[`docs/longread.md`](https://github.com/Scrimal/SPINE-Memory/blob/main/docs/longread.md) — each chapter maps to one SPINE mechanic.

Raw chunks are named `U<number>.md` and paired with `nodes/<ID>.md` by the
trailing number (`U001` ↔ `KEDR_001`).

---

## Quickstart

Install and try it in 60 seconds:

```bash
pip install spine-memory        # core (zero required deps)
pip install spine-memory[mcp]   # + MCP server (fastmcp)

spine init --preset dev         # scaffold .spine/ inside your repo
spine index                     # rebuild reverse_index.json
spine wander --from ADR_001     # walk the graph
spine mcp                       # start the MCP server
```

Or run directly from a checkout (no install):

```bash
# 1. Auto-audit nodes (clean PASS expected)
python tools/_critic_check.py nodes raw anchors/anchor_dump.json

# 2. Validate anchors against the canon
python tools/_check_anchors.py nodes/KEDR_001.md --dump anchors/anchor_dump.json --quiet

# 3. Walk the graph (forward and backlinks)
python tools/_wander.py --from KEDR_001 --hops 2 --folder nodes

# 4. Global quality audit
python tools/_quality_audit.py --nodes nodes --raw raw

# 5. Crosslink generation (dry run / apply)
python tools/_crosslink.py --folder nodes
python tools/_crosslink.py --folder nodes --apply

# 6. MCP server (stdio, for Claude Desktop / Cursor / Windsurf)
pip install -r requirements.txt
python tools/mcp_server.py

# 7. Token savings benchmark
python tools/benchmark_tokens.py

# 8. Rebuild reverse index + refresh anchor canon
#    (recursive node walk; cache.json skips the rebuild when inputs are unchanged)
python tools/_build_index.py

# 9. Nightly consolidation + self-audit
python tools/night_daemon.py --folder nodes

# 10. Import precomputed embedding links (from an external GPU worker)
python tools/_embed_links.py --input embed_links.json --folder nodes
```

---

## MCP tools (read-only)

The MCP server (`spine mcp`) exposes the graph **read-only** — no writes, no
command execution, no network. Tools and what they return:

| Tool | Returns |
|------|---------|
| `spine_overview()` | graph map: node counts by domain/kind/tag + top anchors — call once per session |
| `spine_search(queries)` | list of `{id, domain, impulse, summary}` — word-based (FTS5), several queries are OR-ed |
| `spine_search_anchors(anchor)` | same, single word/prefix (backward-compatible) |
| `spine_list_nodes()` | every node as `{id, domain, impulse}` |
| `spine_read_node(id, layer)` | one layer: `impulse`/`summary`/`cleaned`/`impact`/`source_base` (source_base is quarantined) |
| `spine_wander(start, hops)` | impulse chain from a node or anchor |
| `spine_backlinks(id)` | node ids linking to the given node |
| `spine_for_file(filepath)` | ADR/post-mortem/gotcha nodes bound to a code file |

Search is **word-based, not semantic**: if a phrasing misses, add it as another
query in the same call.

---

## Node format (v2.1)

```
---                          # YAML frontmatter
id: KEDR_001
type: spine_node
domain: Связь
hub: "[[Кедр_Связь]]"
constellation: Кедр-9 Expedition
vectors:
  - "связь::трёхслойный_архив"  # comment required
search_anchors:
  - трёхслойный_архив
chronology:
  roots: "[[U001]]"
  after: "[[KEDR_002]]:continuation"
semantic_links:
  - "[[KEDR_002]]::продолжение"
---

# IMPULSE        — 1–2 lines
# SUMMARY        — 3–5 sentences
# CLEANED_DATA   — ~25 lines of facts
# IMPACT         — strategic_weight + key_insight
# SOURCE_BASE    — ≥70% of the raw source
---
```

Full specification: `methodology/SPINE_METHODOLOGY_EN.md` (RU: `methodology/SPINE_METHODOLOGY.md`).

---

## Ecosystem: agent cartridges on Agensi.io

SPINE-Memory is the free, git-native core. Companion **agent cartridges** are
distributed on [**Agensi.io**](https://www.agensi.io/creators/scrimal):

| Cartridge | What it adds |
|-----------|--------------|
| `repo-immune-system` | write-hook gotcha / dead-end guard + Circuit Breaker |
| `memory-janitor` | recursive index / crosslink / audit + shared `cache.json` |
| `token-diet-context` | KV-prefix-stable compaction + token budget + `scan`/`pipe` |
| `epistemic-code-critic` | Popperian / Bayesian code-review gates + `blast_radius.py` |
| `anti-lobotomy` | persona-lock drift detection + 4 ready presets |

Each cartridge is autonomous (stdlib-only, no imports between them) and talks
through two text contracts: the node YAML frontmatter and the CLI JSON output.
