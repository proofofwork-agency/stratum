"""Bounded verification-location hints; never execution or correctness proof."""
import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .core import StratumError


# Python traceback frames and line-oriented pytest/compiler/JS-style locations.
# These are deliberately conservative: unsupported output remains ordinary data.
FRAMES = re.compile(r'File "([^"\n]+)", line ([0-9]{1,8})|(?:^|\n)[ \t]*(?:at [^\n(]*\()?([^\s():]+):([0-9]{1,8})(?::[0-9]+)?(?=[:\s)]|$)')


def failure_locations(report: Path, root: Path, versions: dict) -> list[dict]:
    if report.stat().st_size > 4_000_000:
        raise StratumError('JUnit report exceeds 4 MB')
    hints = {}
    for case in ET.parse(report).getroot().iter('testcase'):
        for kind in ('failure', 'error'):
            node = case.find(kind)
            if node is None:
                continue
            text = node.get('message', '') + '\n' + ''.join(node.itertext())
            # Last frames often identify the failing expression. Keep at most
            # eight unique locations; no filesystem access follows log paths.
            for match in FRAMES.finditer(text):
                path, line = (match[1], match[2]) if match[1] else (match[3], match[4])
                if '\\' in path or '..' in PurePosixPath(path).parts:
                    continue
                if path.startswith('/'):
                    try:
                        path = Path(path).relative_to(root).as_posix()
                    except ValueError:
                        continue
                else:
                    path = PurePosixPath(path).as_posix()
                number = int(line)
                if path not in versions or number < 1:
                    continue
                key = (path, number)
                hints.pop(key, None)
                hints[key] = {'path':path, 'line':number, 'version':versions[path]}
                if len(hints) > 8:
                    del hints[next(iter(hints))]
    return list(reversed(hints.values()))


def location_chunks(store, scopes, hints):
    """Resolve exact indexed source versions, never arbitrary files from logs."""
    rows = {}
    matched = 0
    for hint in hints:
        for scope in scopes:
            row = store.db.execute(
                "SELECT c.*,s.scope,s.uri,s.kind FROM chunks c JOIN sources s ON s.id=c.source "
                "WHERE s.scope=? AND s.uri=? AND s.kind='file' AND s.hash=? AND c.hash=s.hash "
                "AND c.locator IS NULL AND c.start<=? AND c.end>=? "
                "ORDER BY min(?-c.start,c.end-?) DESC,c.start LIMIT 1",
                (scope, hint['path'], hint['version'], hint['line'], hint['line'], hint['line'], hint['line'])).fetchone()
            if row is not None:
                matched += 1
                rows.setdefault(row['id'], {**dict(row), 'rank':-1.0,
                    'focus_line':hint['line'], 'selection_reason':'verification_location_hint'})
    return list(rows.values()), {'locations':len(hints), 'matched_scope_locations':matched,
                                'candidate_chunks':len(rows), 'semantic_cause_verified':False}
