# Copyright (c) 2026 Andrew Addison. SPDX-License-Identifier: MIT
"""Native source-coverage admission around the unchanged static graph/packer.

No provider, state or worktree creation. Reports contain bounded relative paths,
counts and identities, never source text. Captures stay private in memory.
"""
from __future__ import annotations
from dataclasses import dataclass
from contextlib import contextmanager
from pathlib import Path
import hashlib, os, stat
from . import repo_context as rc

DEFAULT_BUDGET = MAX_BUDGET = 800000
MAX_CAPTURE_BYTES = 4 * MAX_BUDGET
REPORT_PATHS = 32


def budget(value=DEFAULT_BUDGET):
    if type(value) is not int or not 1 <= value <= MAX_BUDGET:
        raise ValueError('context budget must be an integer in 1..800000')
    return value


def required_paths(values):
    if not isinstance(values, (list, tuple)) or len(values) > 65:
        raise ValueError('bounded explicit source paths required')
    for value in values:
        if not isinstance(value, str) or not value or len(value) > 500 or Path(value).is_absolute() or any(x in {'', '.', '..'} for x in value.split('/')) or '\\' in value or any(ord(x) < 32 for x in value):
            raise ValueError('invalid required context path')
    return tuple(sorted(set(values)))


class ContextCoverageError(ValueError):
    def __init__(self, code, diagnostic=None):
        super().__init__(code)
        self.diagnostic = {**(diagnostic or {}), 'ready': False, 'reason': code}


@contextmanager
def _source_fd(repo, rel):
    required_paths([rel]); repo = Path(repo)
    root = os.open(repo, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    current = root; fd = None
    try:
        parts = rel.split('/')
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=current)
            if current != root: os.close(current)
            current = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=current)
        if not stat.S_ISREG(os.fstat(fd).st_mode): raise ContextCoverageError('context_source_unsafe')
        yield fd
    finally:
        if fd is not None: os.close(fd)
        if current != root: os.close(current)
        os.close(root)


def _preflight(repo):
    """No content reads by original graph/packer until eligible paths are safe."""
    repo = Path(repo).absolute()
    try:
        if any(p.is_symlink() for p in [repo, *repo.parents]) or not repo.is_dir():
            raise ContextCoverageError('context_source_unsafe')
        # Original files() performs no file-content reads and rejects eligible
        # symlinks before graph_path/local_deps can read them.
        for p in rc.files(repo):
            with _source_fd(repo, p.relative_to(repo).as_posix()): pass
    except (OSError, ValueError) as exc:
        if isinstance(exc, ContextCoverageError): raise
        raise ContextCoverageError('context_source_unsafe') from None


def _read(repo, rel, strict=True, max_bytes=MAX_CAPTURE_BYTES):
    """No-follow source capture; original universal-newline text semantics."""
    try:
        with _source_fd(repo, rel) as fd:
            before = os.fstat(fd)
            if max_bytes is not None and before.st_size > max_bytes:
                raise ContextCoverageError('context_source_capture_bound_exceeded')
            with os.fdopen(os.dup(fd), 'rb') as stream: raw = stream.read(max_bytes + 1 if max_bytes is not None else -1)
            after = os.fstat(fd); identity = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            if (max_bytes is not None and len(raw) > max_bytes) or identity != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
                raise ContextCoverageError('context_source_changed')
            try: text = raw.decode('utf8', errors='strict').replace('\r\n', '\n').replace('\r', '\n')
            except UnicodeError: raise ContextCoverageError('context_required_source_not_UTF8') from None
            return text, (*identity, hashlib.sha256(raw).hexdigest())
    except OSError:
        raise ContextCoverageError('context_source_unavailable') from None


def read_source(repo, rel):
    """Confined original direct-source read, without imposing a critic budget.

    Keep original strict UTF8/universal-newline behavior. Host callers validate
    the edit scope before invoking this seam; no source follows a symlink.
    """
    repo = Path(repo).absolute()
    if any(p.is_symlink() for p in [repo, *repo.parents]) or not repo.is_dir():
        raise ContextCoverageError('context_source_unsafe')
    return _read(repo, rel, max_bytes=None)[0]


def _bounded(paths):
    shown = []; used = 0
    for value in paths:
        n = len(value.encode('utf8'))
        if len(shown) >= REPORT_PATHS or used + n > 4096: break
        shown.append(value); used += n
    return shown


def _graph(repo, explicit):
    _preflight(repo)
    graph = rc.graph_path(Path(repo))
    missing = sorted(set(explicit) - graph['nodes'].keys())
    if missing: raise ContextCoverageError('context_required_source_missing', {'missing_files': _bounded(missing), 'missing_count': len(missing)})
    return graph, tuple(rc.closure(graph['nodes'], list(explicit)))


def _block(rel, text): return f'\n===== FILE {rel} =====\n{text}\n'


@dataclass
class Capture:
    repo: Path
    explicit: tuple
    required: tuple
    identities: dict
    texts: dict
    graph: dict
    budget_chars: int
    pack: dict | None = None

    def check(self):
        graph, required = _graph(self.repo, self.explicit)
        if required != self.required or {p: graph['nodes'][p]['deps'] for p in required} != self.graph:
            raise ContextCoverageError('context_required_dependencies_changed')
        for rel, identity in self.identities.items():
            if _read(self.repo, rel, rel in self.required)[1] != identity:
                raise ContextCoverageError('context_source_changed')

    def report(self):
        pack = self.pack
        selected = list(pack['selected_files']) if pack else []
        return {'ready': True, 'scope': 'explicit source/seed and statically resolved LOCAL closure only',
                'budget_chars': self.budget_chars, 'required_files': _bounded(self.required), 'required_count': len(self.required),
                'selected_files': _bounded(selected), 'selected_count': len(selected), 'missing_files': [], 'missing_count': 0,
                'reported_paths_limit': REPORT_PATHS, 'reported_path_UTF8_bytes_limit': 4096, 'required_source_raw_sha256': {p: self.identities[p][-1] for p in _bounded(self.required)}, 'required_budget_lower_bound_chars': sum(len(_block(p, self.texts[p])) for p in self.required), 'required_budget_lower_bound_complete': True,
                'packed_block_chars': pack['selected_bytes'] if pack else None,
                'joined_context_chars': len(pack['context']) if pack else None,
                'joined_context_UTF8_bytes': len(pack['context'].encode()) if pack else None,
                'estimated_tokens_not_measured': pack['estimated_tokens'] if pack else None,
                'graph_limits': 'Original static regex resolver; external/system/unresolved imports and preprocessor/build resolution are not proven covered.',
                'runtime_recheck_required': True}


def capture(repo, explicit, budget_chars):
    explicit = required_paths(explicit); limit = budget(budget_chars)
    if not explicit: raise ContextCoverageError('context_required_source_missing')
    graph, required = _graph(repo, explicit); texts = {}; identities = {}
    captured_chars = 0
    for rel in required:
        texts[rel], identities[rel] = _read(repo, rel, True)
        captured_chars += len(_block(rel, texts[rel]))
        if captured_chars > MAX_BUDGET:
            raise ContextCoverageError('context_required_budget_exceeds_maximum', {'budget_chars': limit, 'required_files': _bounded(required), 'required_count': len(required), 'required_budget_lower_bound_chars': captured_chars, 'required_budget_lower_bound_complete': len(texts) == len(required)})
    return Capture(Path(repo), explicit, required, identities, texts, {p: graph['nodes'][p]['deps'] for p in required}, limit)


def packed(repo, seeds, budget_chars, required, repo_id=None):
    c = capture(repo, required, budget_chars)
    pack = rc.pack_path(Path(repo), seeds, c.budget_chars, repo_id)
    if not isinstance(pack, dict) or not isinstance(pack.get('selected_files'), list) or not isinstance(pack.get('context'), str) or type(pack.get('selected_bytes')) is not int or pack.get('budget_chars') != c.budget_chars:
        raise ContextCoverageError('context_packed_shape_mismatch')
    c.pack = pack
    kept = pack['selected_files']
    if len(set(kept)) != len(kept): raise ContextCoverageError('context_selected_files_invalid')
    missing = sorted(set(c.required) - set(kept))
    if missing:
        d = c.report(); d.update({'missing_files': _bounded(missing), 'missing_count': len(missing), 'selected_files': _bounded(kept), 'selected_count': len(kept)})
        raise ContextCoverageError('context_required_source_omitted', d)
    parts = []
    for rel in kept:
        text, identity = _read(c.repo, rel, rel in c.required)
        if rel in c.identities and c.identities[rel] != identity: raise ContextCoverageError('context_source_changed')
        c.identities[rel] = identity; parts.append(_block(rel, text))
    if pack['context'] != ' '.join(parts) or pack['selected_bytes'] != sum(map(len, parts)) or pack['selected_bytes'] > c.budget_chars:
        raise ContextCoverageError('context_packed_content_mismatch')
    c.pack = pack; c.check()
    return c


def verify_prompt(capture, prompt, suffix=''):
    capture.check()
    if not isinstance(prompt, str) or not prompt.endswith(capture.pack['context'] + suffix):
        raise ContextCoverageError('context_prompt_content_mismatch')
    d = capture.report(); d.update({'framed_prompt_chars': len(prompt), 'framed_prompt_UTF8_bytes': len(prompt.encode()), 'wire_bytes': None, 'measured_tokens': None})
    return d


def direct(repo, rel, required, budget_chars, reason='direct_context_incomplete'):
    c = capture(repo, required or [rel], budget_chars)
    if set(c.required) != {rel}:
        d = c.report(); missing = [p for p in c.required if p != rel]
        d.update({'missing_files': _bounded(missing), 'missing_count': len(missing), 'selected_files': [rel], 'selected_count': 1,
                  'action': 'Original direct-source prompt does not supply required local files; budget alone cannot repair this. No automatic augmentation/fallback.'})
        raise ContextCoverageError(reason, d)
    c.check(); return c


def direct_aggregate(captures, texts, budget_chars, separator=''):
    limit = budget(budget_chars)
    if len(captures) != len(texts): raise ContextCoverageError('direct_context_identity_mismatch')
    for c, text in zip(captures, texts):
        if list(c.texts.values()) != [text]: raise ContextCoverageError('direct_context_content_mismatch')
    count = sum(map(len, texts)) + len(separator)
    if count > limit: raise ContextCoverageError('crossover_context_budget_exceeded', {'budget_chars': limit, 'aggregate_source_context_chars': count})
    return {'ready': True, 'scope': 'aggregate actual parent/base source strings plus original parent separators', 'budget_chars': limit,
            'aggregate_source_context_chars': count, 'aggregate_source_UTF8_bytes': sum(len(x.encode()) for x in texts) + len(separator.encode()),
            'source_identities': [{p: v[-1] for p, v in c.identities.items()} for c in captures], 'wire_bytes': None, 'measured_tokens': None}


def diagnose(repo, seeds, budget_chars=DEFAULT_BUDGET, required=None):
    """Credential-free baseline preview; never grants future runtime admission."""
    try:
        c = packed(repo, seeds, budget_chars, required or seeds)
        result = c.report()
        result['required_budget_lower_bound_complete'] = True
        result['crossover'] = {'mode': 'original direct-source prompt', 'runtime_parent_and_aggregate_check_required': True,
                               'baseline_required_local_files': _bounded(c.required),
                               'limitation': 'Multi-file required closure is not inserted into direct-source crossover; runtime fails closed if not supplied.'}
        return result
    except ContextCoverageError as exc:
        return {'budget_chars': budget_chars, 'required_budget_lower_bound_chars': None, 'required_budget_lower_bound_complete': False,
                'packed_block_chars': None, 'joined_context_chars': None, 'joined_context_UTF8_bytes': None,
                'action': 'Restore required files or explicitly raise contextBudgetChars within800000 and rerun doctor. Lower bound does not guarantee greedy selection; no automatic truncation.',
                'runtime_recheck_required': True, **exc.diagnostic}
    except (ValueError, OSError):
        return {'ready': False, 'reason': 'context_input_or_source_unavailable', 'runtime_recheck_required': True}
