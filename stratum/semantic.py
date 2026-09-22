"""Optional local embeddings; lexical retrieval stays usable without this module.

Explicit preparation downloads the model. Queries load local artifacts only.
Vector search is an exact linear scan for small scopes, not a production ANN index.
"""

import hashlib
import heapq
import importlib.metadata
from pathlib import Path
import time

from .core import StratumError, digest, dump


class HybridRetriever:
    def __init__(self, store, *, allow_download=False, cache_dir=None, encoder=None, fingerprint=None):
        started = time.monotonic()
        artifact_bytes = 0
        try:
            import numpy as np
        except ImportError as exc:
            raise StratumError("Install stratum-context-runtime[semantic]") from exc
        self.np, self.store = np, store
        self.stats = {}
        self.model_name = "BAAI/bge-small-en-v1.5"
        if encoder is None:
            try:
                from fastembed import TextEmbedding
            except ImportError as exc:
                raise StratumError("Install stratum-context-runtime[semantic]") from exc
            encoder = TextEmbedding(model_name=self.model_name, threads=2,
                                    cache_dir=str(cache_dir or store.path.parent / "models"),
                                    local_files_only=not allow_download)
            # Pinned fastembed 0.8.0 adapter seam. Include actual artifact bytes,
            # tokenizer/config and package version, not just a mutable model name.
            model_dir = Path(encoder.model._model_dir)
            artifacts = []
            for path in sorted(model_dir.rglob("*")):
                if path.is_file() and path.suffix in {".onnx", ".json", ".txt"}:
                    artifact_bytes += path.stat().st_size
                    with path.open("rb") as stream:
                        artifacts.append([str(path.relative_to(model_dir)), hashlib.file_digest(stream, "sha256").hexdigest()])
            if not artifacts:
                raise StratumError("Cannot fingerprint local embedding model artifacts")
            fingerprint = digest(dump([self.model_name, importlib.metadata.version("fastembed"), artifacts]))
        if not fingerprint:
            raise StratumError("An explicit encoder fingerprint is required")
        self.encoder, self.fingerprint = encoder, fingerprint
        store.db.execute("CREATE TABLE IF NOT EXISTS embeddings(chunk TEXT, model TEXT, vector BLOB, PRIMARY KEY(chunk,model))")
        store.db.execute("CREATE TABLE IF NOT EXISTS query_embeddings(query_hash TEXT, model TEXT, vector BLOB, PRIMARY KEY(query_hash,model))")
        store.db.commit()
        self.initialization = {"model_load_seconds": round(time.monotonic() - started, 3),
                               "artifact_bytes_hashed": artifact_bytes,
                               "onnx_internal_io_measured": False}

    def _rows(self, scopes):
        if not scopes:
            raise StratumError("Explicit scopes are required")
        return self.store.db.execute(f"""SELECT c.*,s.scope,s.uri,s.kind,e.vector
            FROM chunks c JOIN sources s ON s.id=c.source
            LEFT JOIN embeddings e ON e.chunk=c.id AND e.model=?
            WHERE s.scope IN ({','.join('?' for _ in scopes)}) ORDER BY c.id""", [self.fingerprint, *scopes])

    def prepare(self, scopes, max_chunks=5000):
        if type(max_chunks) is not int or not 1 <= max_chunks <= 5000:
            raise StratumError("Embedding preparation limit must be 1..5000 chunks")
        started = time.monotonic()
        pending, skipped = [], 0
        for row in self._rows(scopes):
            if row["vector"] is not None:
                continue
            if len(row["text"]) > 4000:
                skipped += 1
                continue
            pending.append(dict(row))
            if len(pending) > max_chunks:
                raise StratumError("Embedding preparation exceeds chunk limit; select a smaller filtered scope")
        # Per-batch commits bound lock duration. A crash safely leaves some vectors
        # missing; only current chunks with the same fingerprint are searchable.
        for offset in range(0, len(pending), 32):
            batch = pending[offset:offset + 32]
            vectors = list(self.encoder.passage_embed([r["uri"] + "\n" + r["text"] for r in batch]))
            if len(vectors) != len(batch):
                raise StratumError("Embedding backend returned an incomplete batch")
            with self.store.db:
                for row, vector in zip(batch, vectors):
                    arr = self.np.asarray(vector, dtype="<f4")
                    if arr.ndim != 1 or not self.np.isfinite(arr).all() or self.np.linalg.norm(arr) == 0:
                        raise StratumError("Invalid embedding vector")
                    arr = arr / self.np.linalg.norm(arr)
                    self.store.db.execute("INSERT OR REPLACE INTO embeddings VALUES(?,?,?)", (row["id"], self.fingerprint, arr.tobytes()))
        stats = {"model": self.model_name, "fingerprint": self.fingerprint, "embedded_chunks": len(pending),
                 "skipped_oversized_chunks": skipped, "remote_model_calls": 0,
                 "local_embedding_batches": (len(pending) + 31) // 32,
                 "seconds": round(time.monotonic() - started, 3),
                 "coverage": "encoder-window-limited text; oversized chunks skipped"}
        with self.store.db:
            self.store.event("embeddings", stats)
        return stats

    def search(self, query, scopes, limit=80):
        lexical = self.store.search(query, scopes, limit)
        # Scan only IDs and vectors. Candidate text is fetched for winners, not
        # every embedded chunk. The heap and scoring batch are bounded by limit
        # and batch_size rather than corpus size; SQLite owns the cursor.
        cursor = self.store.db.execute(f"""SELECT c.id,e.vector
            FROM chunks c JOIN sources s ON s.id=c.source
            LEFT JOIN embeddings e ON e.chunk=c.id AND e.model=?
            WHERE s.scope IN ({','.join('?' for _ in scopes)}) ORDER BY c.id""", [self.fingerprint, *scopes])
        batch_size = 128
        best, batch, count, available = [], [], 0, 0
        self.stats = {"backend": "local_hybrid_rrf", "model_fingerprint": self.fingerprint,
                      "indexed_chunks": 0, "missing_chunks": 0,
                      "local_embedding_calls": 0, "remote_model_calls": 0,
                      "similarity_is_confidence": False, "initialization": self.initialization,
                      "scoring_batch_limit": batch_size, "max_scoring_batch": 0,
                      "max_retained_candidates": 0, "dense_texts_loaded": 0}
        query_vector = None
        def get_query():
            cached = self.store.db.execute("SELECT vector FROM query_embeddings WHERE query_hash=? AND model=?", (digest(query), self.fingerprint)).fetchone()
            if cached:
                value = self.np.frombuffer(cached[0], dtype='<f4')
            else:
                value = self.np.asarray(next(iter(self.encoder.query_embed(query))), dtype='<f4')
                self.stats['local_embedding_calls'] = 1
            if value.ndim != 1 or not value.size or not self.np.isfinite(value).all() or self.np.linalg.norm(value) == 0:
                raise StratumError('Embedding shape or value mismatch')
            value = value / self.np.linalg.norm(value)
            self.stats['query_cache_hit'] = cached is not None
            if not cached:
                # A query vector is independent of corpus traversal; partial
                # traversal cannot turn stale evidence into a cache hit.
                with self.store.db:
                    self.store.db.execute("INSERT OR REPLACE INTO query_embeddings VALUES(?,?,?)", (digest(query), self.fingerprint, value.tobytes()))
            return value

        def score_batch():
            matrix = self.np.stack([v for _, v, _ in batch])
            if not self.np.isfinite(matrix).all():
                raise StratumError('Embedding shape or value mismatch')
            scores = matrix @ query_vector
            self.stats['max_scoring_batch'] = max(self.stats['max_scoring_batch'], len(batch))
            for (cid, _, ordinal), similarity in zip(batch, scores):
                if similarity < 0.5:
                    continue
                # For equal cosine scores, prefer the earlier ID from ORDER BY.
                candidate = (float(similarity), -ordinal, cid)
                if len(best) < limit:
                    heapq.heappush(best, candidate)
                elif candidate > best[0]:
                    heapq.heapreplace(best, candidate)
            self.stats['max_retained_candidates'] = max(self.stats['max_retained_candidates'], len(best))
            batch.clear()

        try:
            for row in cursor:
                count += 1
                if count > 20000:
                    raise StratumError('Exact semantic scan exceeds 20000 scoped chunks; use a smaller scope')
                if row['vector'] is None:
                    continue
                available += 1
                if query_vector is None:
                    query_vector = get_query()
                vector = self.np.frombuffer(row['vector'], dtype='<f4')
                if vector.ndim != 1 or vector.shape != query_vector.shape:
                    raise StratumError('Embedding shape or value mismatch')
                batch.append((row['id'], vector, count))
                if len(batch) == batch_size:
                    score_batch()
            if batch:
                score_batch()
        except StratumError:
            raise
        except (ValueError, TypeError) as exc:
            raise StratumError('Embedding shape or value mismatch') from exc
        finally:
            cursor.close()
        self.stats.update(indexed_chunks=available, missing_chunks=count-available)
        if not available:
            return lexical
        dense = []
        for similarity, _, cid in sorted(best, reverse=True):
            row = self.store.db.execute('SELECT c.*,s.scope,s.uri,s.kind FROM chunks c JOIN sources s ON s.id=c.source WHERE c.id=?', (cid,)).fetchone()
            if row is not None:
                dense.append({**dict(row), 'semantic_similarity':similarity})
        self.stats['dense_texts_loaded'] = len(dense)
        merged, scores = {}, {}
        for ranked in (lexical, dense):
            for position, row in enumerate(ranked, 1):
                merged[row["id"]] = {**merged.get(row["id"], {}), **row}
                scores[row["id"]] = scores.get(row["id"], 0) + 1 / (60 + position)
        result = sorted(merged.values(), key=lambda r: (-scores[r["id"]], r["id"]))[:limit]
        for row in result:
            row["rank"] = -scores[row["id"]]
        return result
