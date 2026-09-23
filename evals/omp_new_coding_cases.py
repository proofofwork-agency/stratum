"""New authored validation cases, separate from the direct-adapter development set.

Only objective, files, writable paths and public smoke cases enter the model
workspace. Hidden cases are graded by the parent after each run.
"""


def case(value, expected):
    return {'input': value, 'expected': expected}


TASKS = [
    {
        'id': 'py-inclusive-union', 'language': 'python',
        'objective': 'Merge inclusive integer ranges. Endpoints are ordered. Sort by start and merge ranges that overlap or touch (next start <= current end + 1). Return ascending [start,end] pairs; do not mutate input.',
        'files': {'api.py': 'def run(ranges):\n    out = []\n    for start, end in ranges:\n        if out and start <= out[-1][1]:\n            out[-1][1] = max(out[-1][1], end)\n        else:\n            out.append([start, end])\n    return out\n'},
        'writable': ['api.py'],
        'smoke': [case([[5, 7], [1, 2], [3, 4]], [[1, 7]])],
        'heldout': [case([], []), case([[10, 12], [1, 3], [6, 8]], [[1, 3], [6, 8], [10, 12]]),
                    case([[1, 5], [2, 3], [6, 6]], [[1, 6]])],
    },
    {
        'id': 'py-query-multimap', 'language': 'python',
        'objective': 'Parse the query portion of a URL: use text after the first ? and before any #. Split pairs on &, ignore segments without =, split each pair on the first =. Decode percent escapes and plus-as-space in both key and value. Return each key mapped to values in arrival order, preserving blank values.',
        'files': {'api.py': 'def run(url):\n    query = url.split("?", 1)[-1]\n    out = {}\n    for pair in query.split("&"):\n        if "=" in pair:\n            key, value = pair.split("=")\n            out[key] = [value]\n    return out\n'},
        'writable': ['api.py'],
        'smoke': [case('https://x.test/?a=one&a=two#frag', {'a': ['one', 'two']})],
        'heldout': [case('https://x.test/path', {}),
                    case('/?a+b=x%20y&empty=&skip&x%3Dy=v%3D2', {'a b': ['x y'], 'empty': [''], 'x=y': ['v=2']}),
                    case('/?k=%2B&k=+&k=a=b#ignored=1', {'k': ['+', ' ', 'a=b']})],
    },
    {
        'id': 'py-bounded-reach', 'language': 'python',
        'objective': 'Given {"edges": adjacency mapping, "start": node, "max_edges": nonnegative integer}, return all distinct nodes reachable in at most max_edges directed edges, including start, sorted lexicographically. Missing adjacency entries have no neighbors. Handle cycles without recursion.',
        'files': {'api.py': 'def run(x):\n    found = [x["start"]]\n    for node in list(found):\n        found.extend(x["edges"].get(node, []))\n    return sorted(found)\n'},
        'writable': ['api.py'],
        'smoke': [case({'edges': {'a': ['b'], 'b': ['c']}, 'start': 'a', 'max_edges': 1}, ['a', 'b'])],
        'heldout': [case({'edges': {'a': ['b'], 'b': ['a', 'c'], 'c': ['d']}, 'start': 'a', 'max_edges': 2}, ['a', 'b', 'c']),
                    case({'edges': {}, 'start': 'z', 'max_edges': 0}, ['z']),
                    case({'edges': {'a': ['b', 'b'], 'b': ['c']}, 'start': 'a', 'max_edges': 5}, ['a', 'b', 'c'])],
    },
    {
        'id': 'py-unicode-frequency', 'language': 'python',
        'objective': 'For each string, Unicode-normalize with NFKC, strip surrounding whitespace, then casefold. Ignore normalized empty strings. Return counts by normalized string; never mutate the input list.',
        'files': {'api.py': 'def run(items):\n    out = {}\n    for item in items:\n        key = item.lower()\n        out[key] = out.get(key, 0) + 1\n    return out\n'},
        'writable': ['api.py'],
        'smoke': [case([' A ', 'a'], {'a': 2})],
        'heldout': [case(['Straße', 'STRASSE', ''], {'strasse': 2}),
                    case([' Ａ ', 'a', '\t', 'K', 'k'], {'a': 2, 'k': 2}),
                    case([], {})],
    },
    {
        'id': 'py-rotate-grid', 'language': 'python',
        'objective': 'Rotate a rectangular grid 90 degrees clockwise. Return a new nested list. Empty grid and grids with zero columns return []. Do not mutate the input or any input row.',
        'files': {'api.py': 'def run(grid):\n    return [list(row) for row in zip(*grid)]\n'},
        'writable': ['api.py'],
        'smoke': [case([[1, 2, 3], [4, 5, 6]], [[4, 1], [5, 2], [6, 3]])],
        'heldout': [case([], []), case([[], []], []), case([[1]], [[1]]),
                    case([[1, 2], [3, 4], [5, 6]], [[5, 3, 1], [6, 4, 2]])],
    },
    {
        'id': 'py-ledger-rollback', 'language': 'python',
        'objective': 'Start with a balance map. Apply transactions in order, each {"account": string, "delta": integer}; absent accounts start at 0. If any intermediate balance becomes negative, reject all transactions and return {"accepted":false,"balances":original balances}. Otherwise return accepted true and final balances. Do not mutate input balances or transactions.',
        'files': {'ledger.py': 'def apply(balances, txs):\n    out = dict(balances)\n    for tx in txs:\n        name = tx["account"]\n        out[name] = out.get(name, 0) + tx["delta"]\n    return out\n',
                  'api.py': 'from ledger import apply\ndef run(x):\n    final = apply(x["balances"], x["transactions"])\n    return {"accepted": all(v >= 0 for v in final.values()), "balances": final}\n'},
        'writable': ['api.py', 'ledger.py'],
        'smoke': [case({'balances': {'a': 5}, 'transactions': [{'account': 'a', 'delta': -6}, {'account': 'a', 'delta': 3}]},
                       {'accepted': False, 'balances': {'a': 5}})],
        'heldout': [case({'balances': {}, 'transactions': []}, {'accepted': True, 'balances': {}}),
                    case({'balances': {'a': 5}, 'transactions': [{'account': 'a', 'delta': -2}, {'account': 'b', 'delta': 4}]},
                         {'accepted': True, 'balances': {'a': 3, 'b': 4}}),
                    case({'balances': {}, 'transactions': [{'account': 'new', 'delta': -1}, {'account': 'new', 'delta': 2}]},
                         {'accepted': False, 'balances': {}})],
    },
]
