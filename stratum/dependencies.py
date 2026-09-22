"""Bounded static Python import hints, never a claim of runtime resolution."""
from __future__ import annotations

import ast
from pathlib import PurePosixPath


class PythonDependencies:
    def __init__(self, store):
        self.store = store
        self.cache = {}

    def syntax(self, version, text):
        if version in self.cache:
            return self.cache[version]
        imports, definitions = [], {}
        try:
            tree = ast.parse(text)
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    definitions[node.name] = (node.lineno, node.end_lineno)
                elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    for target in targets:
                        if isinstance(target, ast.Name):
                            definitions[target.id] = (node.lineno, node.end_lineno)
            # Include conditional/function-local imports as static possibilities.
            for index, node in enumerate(ast.walk(tree)):
                if index >= 20000 or len(imports) >= 64:
                    break
                if isinstance(node, ast.ImportFrom):
                    imports.extend((node.module or '', node.level, alias.name) for alias in node.names[:16])
                elif isinstance(node, ast.Import):
                    imports.extend((alias.name, 0, None) for alias in node.names[:16])
        except (SyntaxError, RecursionError, ValueError):
            pass
        if len(self.cache) >= 128:
            self.cache.clear()
        result = (imports[:64], definitions)
        self.cache[version] = result
        return result

    def collect(self, scopes, paths, depth=1):
        """Return existing scoped chunks only; never import or execute source."""
        rows, visited, queued = {}, set(), []
        stats = {'backend':'static_python_imports', 'sources_inspected':0, 'resolved_edges':0,
                 'unresolved_edges':0, 'ambiguous_edges':0, 'truncated':False,
                 'runtime_resolution_verified':False}
        for scope in scopes:
            queued.extend((scope, path, 0) for path in paths if path.endswith('.py'))
        while queued and len(visited) < 32:
            scope, uri, level = queued.pop(0)
            if (scope, uri) in visited:
                continue
            visited.add((scope, uri))
            source = self.store.db.execute('SELECT s.*, b.text FROM sources s JOIN blobs b ON b.hash=s.hash WHERE s.scope=? AND s.uri=? AND s.kind=\'file\'', (scope, uri)).fetchone()
            if source is None or not self.store.fresh({'source':source['id'],'hash':source['hash']}):
                continue
            stats['sources_inspected'] += 1
            imports, _ = self.syntax(source['hash'], source['text'])
            for module, relative, symbol in imports:
                if len(rows) >= 32:
                    stats['truncated'] = True
                    break
                if relative:
                    package = list(PurePosixPath(uri).parent.parts)
                    if relative > len(package):
                        stats['unresolved_edges'] += 1
                        continue
                    base = package[:len(package) - relative + 1]
                    prefixes = ['/'.join([*base, *module.split('.')]) if module else '/'.join(base)]
                else:
                    prefixes = [module.replace('.', '/'), 'src/' + module.replace('.', '/')]
                candidates = set()
                for prefix in prefixes:
                    candidates.update([prefix + '.py', prefix + '/__init__.py'])
                    if symbol and symbol != '*':
                        candidates.update([prefix + '/' + symbol + '.py', prefix + '/' + symbol + '/__init__.py'])
                matches = list(self.store.db.execute(
                    f"SELECT s.*, b.text FROM sources s JOIN blobs b ON b.hash=s.hash WHERE s.scope=? AND s.kind='file' AND s.uri IN ({','.join('?' for _ in candidates)})",
                    [scope, *sorted(candidates)]))
                # A package + its submodule is a normal import shape. Prefer an
                # explicitly imported top-level definition; otherwise its module.
                exact = [r for r in matches if symbol and symbol in self.syntax(r['hash'], r['text'])[1]]
                if len(exact) == 1:
                    matches = exact
                elif len(matches) > 1 and symbol:
                    submodules = [r for r in matches if r['uri'].endswith('/' + symbol + '.py') or r['uri'].endswith('/' + symbol + '/__init__.py')]
                    if len(submodules) == 1:
                        matches = submodules
                if len(matches) != 1:
                    stats['ambiguous_edges' if matches else 'unresolved_edges'] += 1
                    continue
                target = matches[0]
                _, names = self.syntax(target['hash'], target['text'])
                lo, hi = names.get(symbol, (1, 40))
                chunks = self.store.db.execute('SELECT c.*, s.scope,s.uri,s.kind FROM chunks c JOIN sources s ON s.id=c.source WHERE c.source=? AND c.hash=? AND c.start<=? AND c.end>=? ORDER BY c.start LIMIT 2',
                                              (target['id'], target['hash'], hi, lo)).fetchall()
                stats['resolved_edges'] += 1
                for chunk in chunks:
                    rows[chunk['id']] = {**dict(chunk), 'rank':-1.0, 'selection_reason':'static_python_import'}
                if level + 1 < depth:
                    queued.append((scope, target['uri'], level + 1))
        stats['truncated'] |= bool(queued)
        stats['candidate_chunks'] = len(rows)
        return list(rows.values()), stats
