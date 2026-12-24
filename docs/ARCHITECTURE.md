# SPINE Architecture

This document describes **how SPINE works internally**. For the *why* and the
node format, see [`methodology/SPINE_METHODOLOGY_EN.md`](../methodology/SPINE_METHODOLOGY_EN.md);
for the *what changed* and the lessons learned, see [`DECISIONS.md`](DECISIONS.md).

SPINE is a **git-native, Markdown/YAML knowledge graph** for long-horizon
agents. It is deliberately **not** a vector database, not a document store, and
not an ORM over JSON. The core runs on the Python stdlib only (`dependencies = []`);
everything else is an optional plugin.

---

## 1. Three-tier topology

Memory is organized as a cognitive hierarchy, not a flat list:

```mermaid
flowchart TB
    D[Domain<br/>50-500 nodes] --> C[Constellation<br/>5-20 nodes]
    C --> N[Node<br/>1 record]
    N --> I[IMPULSE<br/>1-2 lines]
    N --> S[SUMMARY<br/>3-5 sentences]
    N --> CD[CLEANED_DATA<br/>~25 lines]
    N --> SB[SOURCE_BASE<br/>&ge;70% raw]
```

- **Domain** — a broad area (fixed set at graph init).
- **Constellation** — a thematic cluster of 5–20 nodes.
- **Node** — one atomic memory unit: a single Markdown file with YAML frontmatter.

Navigation starts at the top and walks down the funnel — the agent never loads
the whole corpus to find one fact.

---

## 2. Node anatomy

A node is a plain Markdown file. Two parts:

### 2.1 YAML frontmatter (metadata)

```yaml
id: KEDR_001
type: spine_node
domain: Связь
constellation: Кедр-9 Expedition
vectors: ["связь::трёхслойный_архив"]   # direction, comment required
search_anchors: [трёхслойный_архив]     # 3-5, snake_case
chronology: {roots: "[[U001]]", after: "[[KEDR_002]]:continuation"}
semantic_links: ["[[KEDR_002]]::продолжение"]
```

### 2.2 Body (fixed section order)

```
# IMPULSE        — 1–2 lines, the node's "scent"
# SUMMARY        — 3–5 sentences, dry concentrate
# CLEANED_DATA   — ~25 lines, structured facts
# IMPACT         — strategic_weight (0.0–1.0) + key_insight
# SOURCE_BASE    — ≥70% of the raw source, unshortened
```

Invariant: `CLEANED_DATA` is always shorter than `SOURCE_BASE` — the
concentrate serves navigation, the basement serves depth.

### 2.3 Dev overlay (optional, "memory around code")

```yaml
kind: adr | postmortem | gotcha | contract | dead_end
repo_ref: {path, commit, lines}
code_refs: ["src/auth/jwt.py::verify_token@a1b2c3d"]
status: active | superseded | historical
```

SPINE does **not** index source code — LSP / Tree-sitter / ripgrep own that.
SPINE stores *why* a decision was made and binds it to code via a Git pointer,
never a copy of the source.

---

## 3. Data flow

```mermaid
flowchart LR
    Raw[raw/U*.md] --> Node[nodes/*.md]
    Node --> Critic{critic}
    Critic -- PASS --> Index[reverse_index.json + anchor_dump.json]
    Critic -- FAIL --> Node
    Index --> MCP[MCP server read-only]
    MCP --> Agent[Agent]
    Node --> Preflight[spine preflight]
    Preflight --> Agent
```

1. **Ingestion** — raw logs are chunked deterministically (~5,000 chars) into
   `raw/U<number>.md` *before* any LLM call.
2. **Node draft** — the agent writes a node draft and runs the deterministic
   critic on it (zero model tokens: pure Python).
3. **Index compilation** — `_build_index.py` walks `nodes/` recursively and
   compiles `reverse_index.json` (forward/reverse semantic + embed links +
   `code_index`) and refreshes `anchors/anchor_dump.json`. Incremental via
   `cache.json` (per-file `{mtime_ns, size, hash}` fingerprint).
4. **Retrieval** — the MCP server reads only (no writes, no network) and
   returns the right layer for the right question.

---

## 4. Key mechanisms

### 4.1 Progressive disclosure

The agent walks a relevance funnel instead of loading raw chunks upfront:

| Stage | Layer | Size | When |
|-------|-------|------|------|
| Routing & scent | `impulse` + anchors | 1–2 lines | filter candidate clusters |
| Synthesis | `summary` | 3–5 sentences | confirm relevance |
| Precision | `cleaned_data` | ~25 lines | artifact-free facts |
| Forensic depth | `source_base` | ≥70% raw | drill-down / fine-tuning |

`SOURCE_BASE` is never loaded during routing/synthesis — it is the lossless
basement for deep drill-down and future LoRA/QLoRA fine-tuning.

### 4.2 Dual topology

- **Chronology** — `chronology.roots` / `chronology.after` form the linear
  memory spine, with typed relations (`:continuation`, `:genesis`, `:contrast`, …).
- **Semantics** — `semantic_links` are associative edges, built three ways:
  1. manually (deliberate, typed);
  2. by anchor overlap (≥2 shared anchors) via `_crosslink.py`;
  3. by embedding proximity — **optional** (see §4.7).

### 4.3 Reverse index (derived, never edited by hand)

YAML links are unidirectional. `reverse_index.json` is a **derived artifact**
compiled from nodes and enables bidirectional traversal without mutating YAML:

```
forward        {node_id: [target_ids]}
reverse        {target_id: [source_ids]}          (inverted forward)
embed_forward  {node_id: [target_ids]}            (from ## EMBED_LINKS)
embed_reverse  {target_id: [source_ids]}
code_index     {code_path: [node_ids]}            (from code_refs)
```

It is reproducible (`sort_keys`, LF newlines) and skipped on cache hit.

### 4.4 Anchor canon

Anchors (`search_anchors`) are normalized key phrases for instant lookup. The
canon in `anchors/anchor_dump.json` is the single source of truth;
`_check_anchors.py` validates format (snake_case, 2–5 tokens) and flags
duplicates via fuzzy matching against the canon.

### 4.5 Deterministic guardrails (no LLM critic loops)

- `_critic_check.py` — per-node: `IMPULSE ≤ 2 lines`, `SUMMARY ≤ 5 sentences`,
  `SOURCE_BASE ≥ 70%` (only when `chronology.roots` points to a real raw chunk),
  anchor format/canon, vector comments, secret scrub warning, bare-`[[..]]` YAML.
- `_quality_audit.py` — global: source/raw ratio, duplicate synonyms; exits 1 on
  any violation (honest CI signal).

The only model tokens spent are on the final write — never on quality checks.

### 4.6 Night daemon (consolidation + self-audit)

`night_daemon.py` runs periodically and:

- ranks nodes by `eff_weight` (temporal decay via `decay_factor`; code-memory
  and `status: active` nodes stay hot);
- audits for broken/dead links and isolated nodes;
- marks `drifted_code_refs` (code file newer than the node date);
- writes a consolidation briefing into `thoughts/`.

### 4.7 Embed links (optional plugin, external GPU worker)

The agent **never computes vectors**. An external GPU worker does, and
`_embed_links.py` only stores the result into the `## EMBED_LINKS` body section:

```
{"NODE_ID": [["TARGET_ID", 0.88], ...]}   →   ## EMBED_LINKS
                                                 - [[TARGET_ID]] (0.880)
```

This keeps the core stdlib-only: every user plugs in their own embedding model
(or none at all — word search + synonyms already work without embeddings).

### 4.8 MCP server (read-only)

`mcp_server.py` exposes the graph over MCP (FastMCP, optional dep). Tools are
read-only — no writes, no command execution, no network. Untrusted
`source_base` is wrapped in a quarantine tag with `<`→`&lt;` escaping.

---

## 5. Tool map

| Tool | Role |
|------|------|
| `cli.py` | `spine` entry point (init/index/ingest/wander/critic/audit/preflight/hook/… ) |
| `_node_io.py` | canonical reader/writer, parser, `find_spine_root`, secret scrub |
| `_critic_check.py` | deterministic per-node audit |
| `_check_anchors.py` | anchor format + canon validation |
| `_crosslink.py` | semantic links by constellation + anchor overlap |
| `_wander.py` | graph traversal (forward + backlinks) |
| `_quality_audit.py` | global audit (source/raw ratio, synonyms) |
| `_build_index.py` | compile reverse index + anchor canon (recursive, cached) |
| `_embed_links.py` | import precomputed embedding links (external worker) |
| `spine_preflight.py` | "what might break" before an edit |
| `_git_hook.py` | scaffold a code-memory node from a merged PR |
| `night_daemon.py` | nightly consolidation + self-audit |
| `mcp_server.py` | read-only MCP server |
| `benchmark_tokens.py` | token-savings benchmark (raw vs layered) |

---

## 6. Design constraints

1. **Zero required deps.** Core = stdlib. Optional: `fastmcp` (MCP),
   `tiktoken` (token counting).
2. **Deterministic & reproducible.** Indexes and audits are pure functions of
   the node files; `git diff --exit-code` on generated files must stay clean.
3. **Git-native.** Memory is plain files in Git — diff, review, rollback, grep.
4. **One canonical source per concern.** File walking, secret patterns, and
   node parsing live in `_node_io.py`; every tool delegates instead of copying.
5. **Read-only retrieval, write-only ingestion.** The MCP server only reads;
   nodes are written by the agent (or `_git_hook`) through the deterministic
   critic, never through the retrieval path.
