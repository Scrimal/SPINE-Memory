# Changelog

All notable changes to SPINE-Memory are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.10] - 2026-12-26

### Changed

- README: lead with the core advantage (agent/model-agnostic, git-native) — блок
  «The one thing SPINE does differently». PyPI 0.2.9 вышел со старым README без
  этого блока.

### Added

- `spine ingest` — единый pipeline всего цикла: `critic -> crosslink --apply ->
  audit -> index`, fail-fast (exit code шага пробрасывается наружу, следующие
  шаги не запускаются). Покрывает ручную цепочку из SEASON_CLOSE_PROTOCOL.

## [0.2.9] - 2026-12-24

### Added

- FTS5 word search engine in `mcp_server` (`spine_search` with multiple queries,
  synonyms, short descriptions, `spine_overview`); stdlib `sqlite3` only.
- `last_verified` field + `drifted_code_refs` in `night_daemon` (record vs code).
- pi auto-show extension (`extensions/pi/spine-context.ts`) via shared
  `spine preflight` command.
- `docs/ARCHITECTURE.md` + MCP tools reference in README.
- 65+ real coverage tests (node parser, every CLI `main()`, critic branches);
  coverage 50% → 85%, tests 115 → 191.

### Fixed

- CLI exit codes: `--help`→0, no-args→2, unknown command→2.
- `spine init` no longer overwrites user files without `--force`.
- `find_spine_root` no longer falls back to site-packages.
- Single canonical `SECRET_PATTERNS` in `_node_io` (+7 patterns, no false
  `token =`/`password: str` matches).
- Double-import (`site-packages` vs `tools`) in standalone scripts — one
  canonical top-level `import _node_io`.
- `SUMMARY` limit aligned to ≤5 in critic + audit + methodology.
- CI packaging smoke uses `.spine/` paths (init puts files there).

### Changed

- README honesty: dropped `Hebbian`/`battle-tested`/`624`/`zero-token`/`$0.01`
  (no measurement yet).
- Embeddings documented as an **optional plugin** (external GPU worker
  precomputes, `_embed_links.py` stores) — core stays stdlib-only.

## [0.2.8] - 2026-12-02

### Added

- `iter_md_files` in `_node_io` — one recursive walker (skips hidden dirs,
  `_*.md`, `pinned.md`/`README.md`/`index.md`); all tools migrated.
- `spine doctor`, `spine --version`/`-V`, `spine-mcp` console script,
  `spine init --force` (+ `.spine/spine.json` `schema_version: 2`, `.spine/.gitignore`).
- `--no-gotcha` in `spine_preflight`; `--prune-anchors` in `_build_index`;
  `--limit` in `_wander`; `dead_end` as a first-class `CODE_MEMORY` kind.
- `cache.json` per-file entries now `{mtime_ns, size, hash, meta}` with an
  `isinstance` guard for the legacy list format (shared contract with memory-janitor).
- `docs/INTEGRATION.md` (MCP via `uvx`/venv, post-merge hook, CI).
- Secret scrubber in `_git_hook`; secret warning in `_critic_check`.

### Fixed

- `sentence_counter` ignores abbreviations (`e.g.`, `vs.`, `etc.`) and file
  extensions (`.py`, `.md`, ...).
- `add_semantic_link` inserts by string index — a `\1` in `reason` no longer
  corrupts YAML.
- `parse_frontmatter` handles multiline `|`/`>` blocks (proper dedent) and
  strips UTF-8 BOM; `parse_list` keeps commas inside quotes.
- Lock-free hex node ids (`GOTCHA_..._43ca`) recognized by `NODE_ID_RE`/`ID_RE`.
- MCP `source_base` is quarantined in `<untrusted_source_base>` (close-tag escaped).
- night daemon deletes `inbox.md` only if unchanged since read (race-safe).

## [0.2.7] - 2026-12-01

### Added

- `_build_index` walks `nodes/` recursively (nested folders work) and writes a
  shared `cache.json` contract (`cache_version: 1`, per-file
  `[mtime_ns, size, sha256[:12]]`); a second run with unchanged inputs skips
  the rebuild (`reverse_index.json: unchanged (N files, cache hit)`).

## [0.2.6] - 2026-11-30

### Fixed

- `spine_preflight --gotcha-only` now filters matched ids by the impulse map,
  so ADR/post-mortem hits no longer leak as bare `—` and break the `--quiet`
  write-hook mode.
- `_node_io.parse_frontmatter` no longer parses a wikilink scalar like
  `hub: [[Кедр_Связь]]` as an inline list; `key: # comment` followed by a block
  list keeps its list instead of being misread as an empty scalar.
- `_node_io.extract_section` stops `SOURCE_BASE` only on the service
  `## EMBED_LINKS` / `## SEMANTIC_LINKS` headings, not on any `## ` heading
  (raw logs may contain their own headers).
- `_node_io.add_semantic_link` appends after the full `semantic_links:` line,
  so a trailing `# comment` (or an inline `[...]`) no longer gets glued to the
  new item and corrupts the YAML.
- `_crosslink.apply_link` keeps the in-memory `existing_links` set in sync with
  the file after a successful write (the per-node `max` cap was otherwise
  bypassed across multiple pairs in one run).
- `_git_hook` now scaffolds ≥3 two-token anchors by default (single-token kind
  names like `gotcha` failed `_check_anchors` `MIN_TOKENS=2`).
- `_quality_audit` only compares `SOURCE_BASE` against `raw/U*.md` when
  `chronology.roots` points to `[[U...]]`, and no longer requires
  `hub`/`chronology`/`CLEANED>=10` for CODE_MEMORY scaffolds.
- `mcp_server.spine_wander` seeds BFS with all nodes behind an anchor (not just
  the first), and `load_index` is cached by `(file_count, max_mtime)`.
- Docs: `SKILL.md` / `SPINE_METHODOLOGY_EN.md` reference `spine critic`
  (`python tools/_critic_check.py`) instead of the legacy bash `_critic_check.sh`.
- CI: anchor validation is a cross-platform `glob` one-liner (no hardcoded
  `001..006`), plus a `pip install .` packaging smoke from a temp dir.

## [0.2.5] - 2026-11-29

### Added

- `docs/DECISIONS.md` — journal of fixes and lessons ("why" + "how not to
  repeat", complements the "what" in CHANGELOG).

### Fixed

- `spine critic` now propagates the exit code (`sys.exit(res.returncode)`); a
  failing critic no longer lets CI pass silently.
- `_embed_links.inject_embed_links` keeps the closing `---` when
  `## EMBED_LINKS` is the last section (no more `[NO_CLOSE]`).
- `night_daemon`: `inbox.md` resolved from `--thoughts-dir`; inbox removed only
  after the report is written; temporal decay disabled for `active` and
  CODE_MEMORY (`kind: adr|postmortem|gotcha|contract`) nodes.
- `_critic_check._raw_path` matches `raw/U*.md` only when `chronology.roots`
  points to `[[U...]]` (no more `ADR_001` -> `raw/U001.md` false match).
- CI: Python critic (not bash), OS matrix `ubuntu-latest` + `windows-latest`,
  and `git diff --exit-code` on generated indexes.

## [0.2.4] - 2026-11-29

### Added

- `spine://methodology` now works after `pip install`: the EN methodology is
  packaged via `package-data` and read through `importlib.resources`.
- Bilingual `night_daemon` stopwords (RU | EN) for `answer_question`.

### Fixed

- `_quality_audit`: `S>C_RATIO` / `IMP>SUM` compare line counts again (the
  sentence-counter switch had briefly mixed sentences with lines).
- README/RU now point to `_critic_check.py` / `spine critic` instead of the
  legacy shell script.

### Changed

- `publish.yml`: post-build wheel smoke test (install `dist/*.whl`, `spine --help`,
  assert the packaged methodology file) before uploading to PyPI.

## [0.2.3] - 2026-11-29

### Changed

- PyPI publishing switched to Trusted Publishing (OIDC): `id-token: write`
  instead of the `PYPI_API_TOKEN` secret.
- Added `uv.lock` for reproducible builds.
- Bumped `requires-python` to `>=3.10` (the `mcp`/`dev` extras depend on
  `fastmcp`, which requires Python 3.10+); dropped the Python 3.9 classifier.

## [0.2.2] - 2026-11-29

### Added

- Cross-platform critic `tools/_critic_check.py` + `spine critic` CLI command
  with `--json` summary for CI/night_daemon; `_critic_check.sh` is now a thin wrapper.
- `_node_io.sentence_counter()` — shared, decimal/version-dot-safe sentence count.
- `_node_io.paths_match()` — directory-boundary path matching (kills false `endswith` hits).
- `read_node()` returns parsed `strategic_weight` and `timestamp`
  (`created`/`updated`/`last_accessed`).

### Fixed

- `_strip_comment()` no longer cuts `#` inside quotes (`fix #123`, URL `#anchor`).
- `night_daemon` reads canonical `_node_io` fields instead of raw-regex
  strategic_weight/date parsing.
- `mcp_server`: dynamic `nodes_dir` in `load_index`; `spine_preflight` and
  `mcp_server` use `paths_match`.
- BFS traversal uses `collections.deque` instead of `list.pop(0)`.
- `_quality_audit`: SUMMARY limit counts sentences, not lines.
- README/RU demo corpus `3/3` → `6/6 PASS`; methodology EN dedupe `:continuation`.

## [0.2.1] - 2026-11-28

### Added

- `[project.urls]` metadata (Homepage, Repository, Documentation, Issues, Changelog).
- Expanded PyPI classifiers (Python 3.9–3.13, OS Independent, MIT license).
- `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `CHANGELOG.md`.

### Fixed

- Verified README `~` escaping (single `~` throughout; no `~~` strikethrough).

## [0.2.0] - 2026-11-26

### Added

- Canonical node parser `tools/_node_io.py` — one reader/writer instead of six
  ad-hoc regex copies; `SOURCE_BASE` protection, safe `semantic_links` writes.
- Dev overlay: `CODE_MEMORY` (`kind`, `repo_ref`, `code_refs`, `status`),
  `code_index`, `spine_for_file`, `spine_preflight`, `_git_hook`.
- `spine` CLI: `init/index/wander/preflight/mcp/audit/crosslink/hook/daemon/benchmark/embed`.
- Packaging: `pyproject.toml`, zero-dependency core, `publish.yml` on `v*` tags.
- Demo corpus "Кедр-9": `KEDR_001..006` + `docs/longread.md`.

### Fixed

- Graph-root resolution (`find_spine_root`) for `pip install` outside the repo.
- PEP 639 license classifier conflict.
- `_build_index` writes JSON with `newline='\n'` (CRLF protocol).
