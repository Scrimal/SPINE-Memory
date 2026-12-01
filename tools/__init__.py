#!/usr/bin/env python3
"""spine_memory — public API for the SPINE node format.

``tools/`` doubles as the ``spine_memory`` package when pip-installed
(pyproject ``package-dir = {"spine_memory" = "tools"}``). This module is the
single import surface: tools and tests import these names so the canonical
implementation in ``_node_io`` stays the one source of truth.
"""

from ._node_io import (
    read_node,
    find_spine_root,
    paths_match,
    add_semantic_link,
    iter_md_files,
)

__all__ = [
    'read_node',
    'find_spine_root',
    'paths_match',
    'add_semantic_link',
    'iter_md_files',
]
