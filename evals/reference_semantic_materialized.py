"""Frozen pre-streaming semantic search implementation for memory ablation only.

Copied before optimization; uses the same store, embeddings, lexical ranking and
RRF policy as the new implementation. This is not another harness benchmark.
"""
from stratum.semantic import HybridRetriever
from stratum.core import StratumError, digest


class MaterializedReference(HybridRetriever):
    def search(self, query, scopes, limit=80):
        lexical = self.store.search(query, scopes, limit)
        available, vectors, count = [], [], 0
        for value in self._rows(scopes):
            count += 1
            if count > 20000:
                raise StratumError("Exact semantic scan exceeds 20000 scoped chunks; use a smaller scope")
            row = dict(value)
            vector = row.pop("vector")
            if vector is not None:
                available.append(row)
                vectors.append(self.np.frombuffer(vector, dtype="<f4"))
        self.stats = {"backend": "local_hybrid_rrf", "model_fingerprint": self.fingerprint,
                      "indexed_chunks": len(available), "missing_chunks": count - len(available),
                      "local_embedding_calls": 0, "remote_model_calls": 0,
                      "similarity_is_confidence": False, "initialization": self.initialization}
        if not available:
            return lexical
        cached = self.store.db.execute("SELECT vector FROM query_embeddings WHERE query_hash=? AND model=?", (digest(query), self.fingerprint)).fetchone()
        if cached:
            query_vector = self.np.frombuffer(cached[0], dtype="<f4")
        else:
            query_vector = self.np.asarray(next(iter(self.encoder.query_embed(query))), dtype="<f4")
            query_vector /= max(self.np.linalg.norm(query_vector), 1e-12)
            self.stats["local_embedding_calls"] = 1
        self.stats["query_cache_hit"] = cached is not None
        matrix = self.np.stack(vectors)
        if matrix.shape[1] != query_vector.shape[0] or not self.np.isfinite(query_vector).all():
            raise StratumError("Embedding shape or value mismatch")
        similarities = matrix @ query_vector
        if not cached:
            with self.store.db:
                self.store.db.execute("INSERT OR REPLACE INTO query_embeddings VALUES(?,?,?)", (digest(query), self.fingerprint, query_vector.tobytes()))
        dense = []
        for i in self.np.argsort(-similarities)[:limit]:
            if similarities[i] >= 0.5:  # Development heuristic, not calibrated certainty.
                dense.append({**available[i], "semantic_similarity": float(similarities[i])})
        merged, scores = {}, {}
        for ranked in (lexical, dense):
            for position, row in enumerate(ranked, 1):
                merged[row["id"]] = {**merged.get(row["id"], {}), **row}
                scores[row["id"]] = scores.get(row["id"], 0) + 1 / (60 + position)
        result = sorted(merged.values(), key=lambda r: (-scores[r["id"]], r["id"]))[:limit]
        for row in result:
            row["rank"] = -scores[row["id"]]
        return result
