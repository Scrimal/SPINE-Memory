#!/bin/bash
# SPINE critic — thin bash wrapper over the cross-platform Python validator.
# The real logic lives in _critic_check.py (works on Windows without Git Bash
# and can emit JSON for CI). This wrapper only preserves backward compatibility
# with the old `bash tools/_critic_check.sh [nodes] [raw] [anchor_dump]` call.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec python "$SCRIPT_DIR/_critic_check.py" "${1:-nodes}" "${2:-raw}" "${3:-$SCRIPT_DIR/../anchors/anchor_dump.json}"
