# Integration

How to wire SPINE-Memory into other tools. All examples assume Python 3.10+.

## MCP server

The package ships an MCP server (`spine_memory.mcp_server`) exposing the graph
as tools: `spine_list_nodes`, `spine_wander`, `spine_read_node`,
`spine_search_anchors`, `spine_backlinks`, `spine_for_file`.

### Via `uvx` (no local install)

```json
{
  "mcpServers": {
    "spine": {
      "command": "uvx",
      "args": ["--from", "spine-memory", "spine-mcp"]
    }
  }
}
```

### Via a local virtualenv

```json
{
  "mcpServers": {
    "spine": {
      "command": ".venv\\Scripts\\python.exe",
      "args": ["-m", "spine_memory.mcp_server"]
    }
  }
}
```

> `SPINE_DIR` points the server at your graph root. Without it, the server
> resolves the graph by the usual `find_spine_root` order (env → `.spine/` →
> `nodes/` + `reverse_index.json`).

## Git hooks

Rebuild the index after every merge/pull — memory stays fresh as a side effect
of normal work, not a manual step.

```bash
# .git/hooks/post-merge
spine index
```

For a write-time "what might I break" guard, wire the preflight radar:

```bash
# .git/hooks/pre-commit
spine preflight --repo "$(pwd)" --gotcha-only --quiet
```

## CI

```yaml
# .github/workflows/ci.yml (excerpt)
- run: pip install .
- run: spine critic nodes raw anchors/anchor_dump.json
- run: python -m unittest
```
