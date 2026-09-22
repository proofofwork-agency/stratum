"""Small source excerpts for retained claims, never semantic verification.

Return only contiguous complete lines (or a complete structural projection).
Oversized lines are omitted rather than clipped into a misleading quotation.
"""
import json

from .core import words


def match_source_value(value, rows: list[dict]) -> dict | None:
    """Classify an exact whole-line value, not whether its assertion is true.

    Lines use the same newline normalization as compiler evidence. Substrings,
    paraphrases, inferred conclusions and partial structural values do not match.
    Callers must validate source freshness and scope before and after compilation.
    """
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        return None
    for ref_index, row in enumerate(rows):
        source = {'ref_index':ref_index, 'scope':row['scope'], 'path':row['uri'],
                  'freshness':'verified_local_bytes' if row['kind']=='file' else 'latest_ingested_snapshot'}
        if row.get('locator'):
            if value == row['text']:
                return {'grade':'current_structured_projection', 'source':{**source,'locator':json.loads(row['locator'])}}
            continue
        lines, quoted = row['text'].splitlines(), value.splitlines()
        if not quoted:
            continue
        for offset in range(len(lines)-len(quoted)+1):
            if lines[offset:offset+len(quoted)] == quoted:
                return {'grade':'current_source_excerpt',
                        'source':{**source,'lines':[row['start']+offset,row['start']+offset+len(quoted)-1],
                                  'partial_chunk':offset!=0 or len(quoted)!=len(lines)}}
    return None


def excerpt(row: dict, hint: str, max_bytes: int = 512) -> dict | None:
    lines = row['text'].splitlines()
    if not lines:
        return None
    result = {'ref':row['id'], 'scope':row['scope'], 'path':row['uri'],
              'freshness':'verified_local_bytes' if row['kind']=='file' else 'latest_ingested_snapshot'}
    if row.get('locator'):
        if len(row['text'].encode()) > max_bytes:
            return None
        return {**result, 'locator':json.loads(row['locator']), 'text':row['text']}
    wanted = set(words(hint))
    center = max(range(len(lines)), key=lambda i:len(wanted.intersection(words(lines[i]))))
    for radius in (len(lines), 2, 1, 0):
        lo, hi = max(0, center-radius), min(len(lines), center+radius+1)
        text = '\n'.join(lines[lo:hi])
        if text and len(text.encode()) <= max_bytes:
            return {**result, 'lines':[row['start']+lo, row['start']+hi-1],
                    'text':text, 'partial_chunk':lo!=0 or hi!=len(lines)}
    return None
