# Changelog

All notable changes to SPINE-Memory are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
