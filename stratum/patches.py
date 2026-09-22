"""Strict unified hunks: original coordinates, exact bytes, no offset or fuzz."""
import re

from .core import StratumError


HEADER = re.compile(r'@@ -(\d{1,8})(?:,(\d{1,8}))? \+(\d{1,8})(?:,(\d{1,8}))? @@[^\r\n]*\r?\n?\Z')
NO_NEWLINE = '\\ No newline at end of file'


def lf_lines(text):
    """Split only on LF; retain CR bytes and a final unterminated line."""
    pieces = text.split('\n')
    return [piece+'\n' for piece in pieces[:-1]] + ([pieces[-1]] if pieces[-1] else [])


def apply_hunks(before: str, diff: str) -> tuple[str, list[tuple[int, int]]]:
    if re.search(r'[\v\f\x1c-\x1e\x85\u2028\u2029]|\r(?!\n)', before):
        raise StratumError('Unified source lines must use LF or CRLF, not other line separators')
    if not isinstance(diff, str) or not diff or len(diff.encode()) > 2_000_000:
        raise StratumError('Unified diff must be nonempty text of at most 2 MB')
    source, patch = lf_lines(before), lf_lines(diff)
    output, required = [], []
    cursor, index, hunks, previous_start = 0, 0, 0, -1
    while index < len(patch):
        match = HEADER.fullmatch(patch[index])
        if not match:
            raise StratumError('Expected unified @@ hunk header; file headers and metadata are not accepted')
        old_start, old_count, new_start, new_count = (int(match[1]), int(match[2] or 1), int(match[3]), int(match[4] or 1))
        start = old_start - 1 if old_count else old_start
        destination = new_start - 1 if new_count else new_start
        if start < cursor or start <= previous_start or start > len(source) or start+old_count > len(source):
            raise StratumError('Unified hunks overlap, are unordered, or exceed the original source')
        output.extend(source[cursor:start])
        if destination != len(output):
            raise StratumError('Unified destination coordinate does not match preceding hunks')
        hunks += 1
        if hunks > 64:
            raise StratumError('At most 64 unified hunks are permitted per file')
        index += 1
        records = []
        while index < len(patch) and not patch[index].startswith('@@ '):
            line = patch[index]
            if line.rstrip('\r\n') == NO_NEWLINE:
                if not records or not records[-1][1].endswith('\n'):
                    raise StratumError('Misplaced no-newline marker')
                records[-1] = (records[-1][0], records[-1][1][:-1])
            elif line[:1] in {' ', '-', '+'} and line.endswith('\n'):
                records.append((line[0], line[1:]))
            else:
                raise StratumError('Invalid unified hunk line; use prefixes and explicit no-newline markers')
            index += 1
        old = [text for kind,text in records if kind in {' ', '-'}]
        new = [text for kind,text in records if kind in {' ', '+'}]
        if len(old) != old_count or len(new) != new_count or not any(kind in {'-', '+'} for kind,_ in records):
            raise StratumError('Unified hunk counts do not match its changes')
        if old != source[start:start+old_count]:
            raise StratumError('Unified context mismatch; offsets, whitespace repair and fuzz are disabled')
        output.extend(new)
        if old_count:
            required.append((start+1, start+old_count))
        elif source:
            # Zero-context insertions still require seeing the insertion boundary.
            required.append((max(1,start), min(len(source),start+1)))
        cursor, previous_start = start+old_count, start
    output.extend(source[cursor:])
    # A no-newline marker may only describe EOF in the respective file.
    if any(not line.endswith('\n') for line in output[:-1]):
        raise StratumError('An unterminated output line is only valid at EOF')
    return ''.join(output), required


def require_visible(ranges, evidence, path, version):
    visible = sorted(e['lines'] for e in evidence if e.get('path')==path
                     and e.get('version')==version and 'lines' in e)
    for lo, hi in ranges:
        cursor = lo
        for start, end in visible:
            if start <= cursor <= end:
                cursor = end+1
            if cursor > hi:
                break
        if cursor <= hi:
            raise StratumError('Unified edit touches lines absent from this request; research them first')
