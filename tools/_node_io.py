#!/usr/bin/env python3
"""SPINE node I/O — canonical read/write of SPINE nodes.

Single source of truth for parsing SPINE node files (Markdown + YAML
frontmatter). All tools (_build_index, _crosslink, _wander, mcp_server,
night_daemon, critic) should read nodes through this module so they see the
same structure. Zero external dependencies (stdlib only).

Contract
--------
- A node is: YAML frontmatter between the first ``---`` line and the next
  ``---`` line, followed by a Markdown body.
- Frontmatter lists may be block style (``- item``) or inline (``[a, b]``).
- In the body, ``# SOURCE_BASE`` is the LAST H1 section. It swallows
  everything after it up to (but excluding) any ``## `` H2 metadata sections
  (``## SEMANTIC_LINKS`` / ``## EMBED_LINKS``) or the final closing ``---``.
  This protects raw logs containing ``#`` or ``---`` from being truncated.
"""

import os
import re
import sys
from datetime import datetime

# Secret patterns — one canonical list for the whole package (feedback #10).
# Values that look like secrets (a literal of >= 8 chars) are caught; type
# annotations (`password: str`) and calls (`token = get_token()`) are NOT.
SECRET_PATTERNS = [
    re.compile(r'(?i)\b(postgres_url|database_url|mysql_url|redis_url|connection_string)\b\s*[:=]\s*\S+'),
    re.compile(r'\bsk-(?:proj-)?[A-Za-z0-9]{16,}\b'),
    re.compile(r'\bsk-ant-[A-Za-z0-9\-_]{20,}\b'),
    re.compile(r'\bghp_[A-Za-z0-9]{20,}\b'),
    re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}\b'),
    re.compile(r'\bAKIA[0-9A-Z]{16}\b'),
    re.compile(r'Bearer\s+[A-Za-z0-9\-._~+/]+=*'),
    re.compile(r'\b\d{6,10}:[A-Za-z0-9_-]{30,}\b'),
    re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----'),
    re.compile(r'(?:postgres|postgresql|mysql|redis|mongodb)://[^\s"\']+:[^\s"\'@]+@'),
    re.compile(r'(?i)\b(password|passwd|pwd|secret|api_key|apikey|token|access_key|db_password)\b\s*[:=]\s*["\']?[A-Za-z0-9_\-./+]{8,}["\']?(?![A-Za-z0-9_(])'),
]

REDACTED = '[REDACTED_SECRET]'


def scrub_secrets(text):
    """Redact known secret formats from ``text`` (write hooks, critic)."""
    if not text:
        return text
    for rx in SECRET_PATTERNS:
        text = rx.sub(REDACTED, text)
    return text

# The first ``---`` opens the frontmatter; the closing one must be a ``---``
# on its own line. Everything after it is the body.
_LIST_ITEM_RE = re.compile(r'^\s*-\s+(.*)$')


def split_frontmatter(content):
    """Return (frontmatter_text, body) or (None, content) if malformed.

    frontmatter_text has no surrounding newlines; body keeps any blank lines
    that follow the closing ``---`` so the file can be reassembled exactly.
    """
    # UTF-8 BOM on Windows: a leading U+FEFF breaks the '---' detection.
    content = content.lstrip('\ufeff')
    if not content.startswith('---'):
        return None, content
    lines = content.split('\n')
    for i in range(1, len(lines)):
        if lines[i].strip() == '---':
            return '\n'.join(lines[1:i]), '\n'.join(lines[i + 1:])
    return None, content


def find_spine_root():
    """Return the graph root dir (the folder that owns nodes/ + reverse_index.json).

    Priority:
      1. SPINE_DIR env var
      2. .spine/ in cwd or an ancestor
      3. cwd, if it looks like a graph root (nodes/ + reverse_index.json)
      4. the checkout root (parent of this file's directory)

    This makes pip-installed tools resolve the *user's* graph, not the
    package's site-packages folder.
    """
    env = os.environ.get('SPINE_DIR')
    if env and os.path.isdir(env):
        return os.path.abspath(env)

    cur = os.path.abspath(os.getcwd())
    while True:
        candidate = os.path.join(cur, '.spine')
        if os.path.isdir(candidate):
            return candidate
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent

    cwd = os.path.abspath(os.getcwd())
    if os.path.isdir(os.path.join(cwd, 'nodes')) and \
       os.path.exists(os.path.join(cwd, 'reverse_index.json')):
        return cwd

    # Checkout fallback: only when the checkout root actually IS a graph root
    # (has nodes/ + reverse_index.json). A pip-installed copy resolves this to
    # site-packages/, which is NOT a graph root and must never be written to.
    checkout = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.isdir(os.path.join(checkout, 'nodes')) and \
       os.path.exists(os.path.join(checkout, 'reverse_index.json')):
        return checkout

    return None


def require_spine_root():
    """Return the graph root, or exit(1) with a clear message if absent.

    CLI entry points call this once in main(). find_spine_root() returns None
    when no graph is present so modules stay importable; commands that need a
    graph must fail loudly instead of writing into site-packages.
    """
    root = find_spine_root()
    if root is None:
        print('ERROR: no SPINE graph found (no .spine/ and no nodes/ + '
              'reverse_index.json). Run `spine init` or set SPINE_DIR.',
              file=sys.stderr)
        sys.exit(1)
    return root


_SERVICE_FILES = {'pinned.md', 'pinned.compact.md', 'README.md', 'index.md'}


def iter_md_files(folder, skip=('.git', 'archive', '__pycache__')):
    """Yield ``.md`` node paths under ``folder``, recursively.

    Skips VCS/archive/cache dirs and hidden dirs (``.*``), plus ``_*.md``
    scaffolds and service files (``pinned.md``, ``README.md``, ``index.md``).
    ``followlinks=False`` and a no-op ``onerror`` swallow broken symlinks /
    permission errors so one unreadable folder never kills an index build.
    """
    for root, dirs, files in os.walk(folder, followlinks=False,
                                     onerror=lambda e: None):
        dirs[:] = [d for d in dirs
                   if d not in skip and not d.startswith('.')]
        for fn in sorted(files):
            if not fn.endswith('.md'):
                continue
            if fn.startswith('_') or fn in _SERVICE_FILES:
                continue
            yield os.path.join(root, fn)


def _unquote(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        return s[1:-1]
    return s


def _strip_comment(s):
    """Strip a trailing ``# comment`` but keep ``#`` inside quotes."""
    s = s.strip()
    quote = None
    for i, ch in enumerate(s):
        if ch in ('"', "'"):
            if quote is None:
                quote = ch
            elif quote == ch:
                quote = None
        elif ch == '#' and quote is None:
            return s[:i].rstrip()
    return s


_SENTENCE_END_RE = re.compile(r'[.!?](?=\s+[A-ZА-ЯЁ0-9]|\s*$)')
# Abbreviations whose trailing dot must never count as a sentence boundary:
#   "Use e.g. This" / "A vs. B" / "etc. Next".
_ABBREV_DOT_RE = re.compile(r'\b(e\.g|i\.e|vs|etc)\.', re.IGNORECASE)
# File extensions appearing mid-sentence: "run tests.py Now".
_EXT_DOT_RE = re.compile(r'\.(py|md|json|yml|yaml)(?=\s|[.!?]|$)', re.IGNORECASE)
# Markdown list items ("- fact", "* fact", "1. fact") count as one unit each
# even without a trailing sentence dot, so a bullet list cannot bypass the
# summary length limit.
_LIST_MARKER_RE = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s+\S', re.MULTILINE)


def sentence_counter(text):
    """Count sentences in ``text``.

    Terminators are ``. ! ?`` followed by whitespace + uppercase/digit (or end
    of text). Dots that are NOT terminators are masked first: dots BETWEEN
    digits (``142.8``, ``v0.2.1``), abbreviation dots (``e.g.``, ``i.e.``,
    ``vs.``, ``etc.``) and file-extension dots (``tests.py``). Markdown list
    items are also one unit each.
    """
    if not text:
        return 0
    masked = re.sub(r'(?<=\d)\.(?=\d)', '', text)
    masked = _ABBREV_DOT_RE.sub(r'\1', masked)
    masked = _EXT_DOT_RE.sub(r'\1', masked)
    sentences = len(_SENTENCE_END_RE.findall(masked))
    list_items = len(_LIST_MARKER_RE.findall(text))
    return max(sentences, list_items)


def paths_match(fp, ref):
    """True if two file paths refer to the same file, ignoring ``\\`` vs ``/``.

    The suffix match requires a directory boundary, so ``my_utils.py`` does
    NOT match ``utils.py`` (kills the false ``endswith`` hits from the audit).
    """
    if not fp or not ref:
        return False
    a = fp.replace('\\', '/')
    b = ref.replace('\\', '/')
    return a == b or a.endswith('/' + b) or b.endswith('/' + a)


def _split_inline(inner):
    """Split ``a, "b, c", d`` on top-level commas (commas inside quotes kept)."""
    parts, buf, quote = [], [], None
    for ch in inner:
        if ch in ('"', "'"):
            if quote is None:
                quote = ch
            elif quote == ch:
                quote = None
        if ch == ',' and quote is None:
            parts.append(''.join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    tail = ''.join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def parse_list(value):
    """Parse a list given as inline ``[a, b]`` or block ``- a\\n- b`` text."""
    if isinstance(value, list):
        return value
    if value is None:
        return []
    text = value.strip()
    if text.startswith('['):
        inner = text[1:-1]
        return [_unquote(x) for x in _split_inline(inner) if x.strip()]
    # block list (lines like "- item" with optional # comment)
    out = []
    for line in text.split('\n'):
        m = _LIST_ITEM_RE.match(line)
        if m:
            item = _strip_comment(m.group(1))
            item = _unquote(item)
            if item:
                out.append(item)
    return out


def parse_frontmatter(fm_text):
    """Parse the YAML subset used by SPINE into a dict.

    Handles: scalars, inline lists ``[a, b]``, block lists ``- item`` and
    simple nested maps (e.g. ``chronology:`` with ``roots:`` / ``after:``).
    """
    data = {}
    lines = fm_text.split('\n')
    i, n = 0, len(lines)

    def _indent(l):
        return len(l) - len(l.lstrip(' \t'))

    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            i += 1
            continue

        m = re.match(r'^([A-Za-z_][\w.-]*):\s*(.*)$', line)
        if not m:
            i += 1
            continue

        key = m.group(1)
        rest = m.group(2).strip()

        # Inline list. A wikilink value like ``hub: [[Кедр_Связь]]`` also
        # starts/ends with brackets but is a scalar, not a list — skip it.
        if rest.startswith('[') and rest.endswith(']') and not rest.startswith('[['):
            data[key] = parse_list(rest)
            i += 1
            continue

        # Block value: collect following lines more indented than the key.
        # Covers 'key:' (empty), 'key: # comment' (bare comment), and YAML
        # literal/folded scalars 'key: |' / 'key: >' (multi-line text).
        if rest in ('', '|', '>') or rest.startswith('#'):
            base_indent = _indent(line)
            block = []
            j = i + 1
            while j < n:
                l2 = lines[j]
                if not l2.strip():
                    block.append(l2)
                    j += 1
                    continue
                if _indent(l2) > base_indent or l2.strip().startswith('#'):
                    block.append(l2)
                    j += 1
                    continue
                break
            block_text = '\n'.join(block)
            if rest in ('|', '>'):
                # Literal/folded scalar: keep as one multi-line value, dedenting
                # the block's common indent (YAML-style) — a bare .strip() would
                # leave the 2nd+ lines indented.
                content_lines = [b for b in block if b.strip()]
                if content_lines:
                    min_indent = min(_indent(b) for b in content_lines)
                    data[key] = '\n'.join(
                        (b[min_indent:] if len(b) >= min_indent else b)
                        for b in block
                    ).strip()
                else:
                    data[key] = ''
            elif any(_LIST_ITEM_RE.match(b) for b in block if b.strip()):
                data[key] = parse_list(block_text)
            else:
                data[key] = _parse_block_map(block_text)
            i = j
            continue

        # Scalar (strip trailing comment, but keep value before it).
        data[key] = _unquote(_strip_comment(rest))
        i += 1

    # Optional schema_version gate: default 2; a higher version comes from a
    # newer core and must be reported on stderr (stdout is machine-readable
    # in tools like ``_critic_check --json``).
    try:
        sv = int(str(data.get('schema_version', 2)))
    except (TypeError, ValueError):
        sv = 2
    if sv > 2:
        print('WARN: node schema_version=%d > 2 (upgrade spine-memory)'
              % sv, file=sys.stderr)
    return data


def _parse_block_map(text):
    out = {}
    for line in text.split('\n'):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        m = re.match(r'^([A-Za-z_][\w.-]*):\s*(.*)$', line)
        if m:
            out[m.group(1)] = _unquote(_strip_comment(m.group(2)))
    return out


def extract_section(content, name):
    """Extract one H1 body section (e.g. ``# IMPULSE``).

    ``SOURCE_BASE`` is special: raw logs may contain ``#`` comment lines and
    ``---`` separators, so it only stops at a ``## `` H2 metadata section or
    the FINAL closing ``---`` (the last non-empty line of the file).
    """
    marker = '# ' + name
    lines = content.split('\n')
    start = None
    for idx, line in enumerate(lines):
        if line.strip() == marker:
            start = idx
            break
    if start is None:
        return ''

    is_source = (name == 'SOURCE_BASE')
    last_nonempty = None
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip():
            last_nonempty = i
            break

    out = []
    for i, line in enumerate(lines[start + 1:], start=start + 1):
        s = line.strip()
        # H2 metadata boundary — stop ONLY on the two known service sections,
        # not on any ``## `` heading (raw logs inside SOURCE_BASE may contain
        # their own ``## `` headers that must not truncate the section).
        if s == '## EMBED_LINKS' or s == '## SEMANTIC_LINKS':
            break
        if is_source:
            # SOURCE_BASE: do NOT stop on '# ' (raw logs may contain comments);
            # stop on '---' only if it is the final closing separator.
            if s == '---' and i == last_nonempty:
                break
        else:
            # Regular sections stop at the next H1 or any standalone '---'.
            if (s.startswith('# ') and s != marker) or s == '---':
                break
        out.append(line)
    return '\n'.join(out).strip()


def parse_body(body):
    """Return {section_name: text} for H1 sections plus H2 link sections."""
    sections = {}
    for name in ('IMPULSE', 'SUMMARY', 'CLEANED_DATA', 'IMPACT', 'SOURCE_BASE'):
        sections[name.lower()] = extract_section(body, name)

    for h2, key in (('## SEMANTIC_LINKS', 'semantic_links_body'),
                    ('## EMBED_LINKS', 'embed_links')):
        m = re.search(re.escape(h2) + r'\s*\n((?:- .*\n?)*)', body)
        if m:
            sections[key] = re.findall(r'\[\[([^\]]+)\]\]', m.group(1))
        else:
            sections[key] = []
    return sections


def read_node(path):
    """Read a node file into a canonical dict.

    Returns ``None`` if the file has no valid frontmatter.
    """
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read()

    fm_text, body = split_frontmatter(content)
    if fm_text is None:
        return None

    fm = parse_frontmatter(fm_text)
    secs = parse_body(body)

    nid = fm.get('id') or os.path.basename(path).replace('.md', '')

    impulse = secs.get('impulse', '')
    if not impulse:
        # Legacy: some nodes stored the impulse in the YAML frontmatter.
        m = re.search(r'impulse:\s*[|>]\s*\n((?:  .*\n?)*)', fm_text)
        if m:
            impulse = m.group(1).strip()

    sem = []
    # semantic_links in YAML are full "[[TARGET]]::reason" strings; tools
    # traverse by target id, so extract the inner [[...]] part.
    for link in (fm.get('semantic_links') or []):
        m = re.search(r'\[\[([^\]]+)\]\]', link)
        if m:
            sem.append(m.group(1))
    # Merge body ## SEMANTIC_LINKS for backward compatibility.
    for l in secs.get('semantic_links_body', []):
        if l not in sem:
            sem.append(l)

    # strategic_weight lives in the # IMPACT body section, not in the YAML.
    sw = None
    m = re.search(r'strategic_weight:\s*([\d.]+)', secs.get('impact', ''))
    if m:
        try:
            sw = float(m.group(1))
        except ValueError:
            sw = None

    # Parsed timestamp: last_accessed > updated > created, else file mtime.
    ts = None
    for key in ('last_accessed', 'updated', 'created'):
        v = fm.get(key)
        if v:
            try:
                ts = datetime.strptime(str(v)[:10], '%Y-%m-%d').timestamp()
                break
            except ValueError:
                pass
    if ts is None:
        ts = os.path.getmtime(path)

    return {
        'id': nid,
        'path': path,
        'frontmatter': fm,
        'tags': fm.get('tags') or [],
        'domain': fm.get('domain'),
        'hub': fm.get('hub'),
        'constellation': fm.get('constellation'),
        'vectors': fm.get('vectors') or [],
        'search_anchors': fm.get('search_anchors') or [],
        'synonyms': fm.get('synonyms') or [],
        'chronology': fm.get('chronology') or {},
        'semantic_links': sem,
        'embed_links': secs.get('embed_links', []),
        'impulse': impulse,
        'summary': secs.get('summary', ''),
        'cleaned_data': secs.get('cleaned_data', ''),
        'impact': secs.get('impact', ''),
        'source_base': secs.get('source_base', ''),
        'strategic_weight': sw,
        'timestamp': ts,
        'created': fm.get('created'),
        'updated': fm.get('updated'),
        'last_accessed': fm.get('last_accessed'),
        'last_verified': fm.get('last_verified'),
        # dev-overlay fields (CODE_MEMORY preset) — generic frontmatter pass-through
        'kind': fm.get('kind'),
        'status': fm.get('status'),
        'code_refs': fm.get('code_refs') or [],
        'repo_ref': fm.get('repo_ref') or {},
    }


def add_semantic_link(path, target, reason):
    """Safely append ``[[target]]::reason`` to the frontmatter semantic_links.

    Handles a missing field and an empty ``semantic_links: []`` without
    corrupting the YAML. Returns True if the file was changed.
    """
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()

    fm_text, body = split_frontmatter(content)
    if fm_text is None:
        return False

    fm = parse_frontmatter(fm_text)
    links = list(fm.get('semantic_links') or [])
    target_mark = '[[%s]]' % target
    if any(target_mark in l for l in links):
        return False

    new_link = '[[%s]]::%s' % (target, reason)
    fm_text = fm_text.rstrip('\n')

    if 'semantic_links:' in fm_text:
        # Clear an empty inline list before inserting.
        fm_new = re.sub(r'semantic_links:\s*\[\]', 'semantic_links:', fm_text, count=1)
        # Insert AFTER the whole 'semantic_links:' line by string index, not via
        # a re.sub replacement template. A '\1' inside ``reason`` used to be
        # interpreted as a YAML backreference and corrupted the link.
        m = re.search(r'^semantic_links:.*$', fm_new, flags=re.MULTILINE)
        if m:
            end = m.end()
            fm_new = fm_new[:end] + '\n  - "%s"' % new_link + fm_new[end:]
        else:
            fm_new = fm_new.rstrip() + '\n  - "%s"' % new_link
    else:
        fm_new = fm_text.rstrip() + '\nsemantic_links:\n  - "%s"' % new_link

    # Reassemble with explicit newlines around both '---' delimiters so they
    # never glue to the first YAML key or to the body heading.
    new_content = '---\n' + fm_new + '\n---\n' + body
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new_content)
    return True


if __name__ == '__main__':
    import sys
    for p in sys.argv[1:]:
        d = read_node(p)
        if d is None:
            print('MALFORMED: %s' % p)
            continue
        print('%s | domain=%s | anchors=%d | sem=%d | embed=%d | src=%dB' % (
            d['id'], d['domain'], len(d['search_anchors']),
            len(d['semantic_links']), len(d['embed_links']),
            len(d['source_base'])))
