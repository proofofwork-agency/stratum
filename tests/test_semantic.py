import importlib.util
from pathlib import Path
import tempfile
import unittest

from stratum.compiler import Compiler
from stratum.core import StratumError
from stratum.store import Store


class FakeEncoder:
    """Controlled vectors test storage/routing invariants, not semantic quality."""
    def passage_embed(self, texts):
        return ([1., 0.] if "amber" in text else [0., 1.] for text in texts)
    def query_embed(self, text):
        return iter([[1., 0.]])


@unittest.skipUnless(importlib.util.find_spec("numpy"), "optional semantic dependencies not installed")
class SemanticTest(unittest.TestCase):
    def setUp(self):
        from stratum.semantic import HybridRetriever
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "state.sqlite")
        self.retriever = HybridRetriever(self.store, encoder=FakeEncoder(), fingerprint="fake-v1")
        self.compiler = Compiler(self.store, retriever=self.retriever)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_semantic_only_matches_are_scoped_and_inference_is_counted(self):
        with self.store.db:
            self.store.ingest("public", "a", "amber approved")
            self.store.ingest("private", "secret", "amber private sentinel")
        self.retriever.prepare(["public", "private"])
        packet = self.compiler.research("nonliteralquery", ["public"])
        self.assertEqual(len(packet["request"]["evidence"]), 1)
        self.assertNotIn("sentinel", str(packet))
        self.assertEqual(packet["stats"]["retrieval_model_calls"], 1)
        self.assertEqual(packet["stats"]["retrieval"]["remote_model_calls"], 0)
        repeated = self.compiler.research("nonliteralquery", ["public"])
        self.assertEqual(repeated["stats"]["retrieval_model_calls"], 0)
        self.assertTrue(repeated["stats"]["retrieval"]["query_cache_hit"])

    def test_changed_chunk_loses_old_vector_and_preparation_is_incremental(self):
        with self.store.db:
            self.store.ingest("docs", "a", "amber before")
        self.assertEqual(self.retriever.prepare(["docs"])["embedded_chunks"], 1)
        self.assertEqual(self.retriever.prepare(["docs"])["embedded_chunks"], 0)
        with self.store.db:
            self.store.ingest("docs", "a", "violet after")
        packet = self.compiler.research("nonliteralquery", ["docs"])
        self.assertEqual(packet["request"]["evidence"], [])
        self.assertEqual(packet["stats"]["retrieval"]["missing_chunks"], 1)
        self.assertEqual(self.retriever.prepare(["docs"])["embedded_chunks"], 1)

    def test_model_fingerprint_change_prevents_vector_reuse(self):
        from stratum.semantic import HybridRetriever
        with self.store.db:
            self.store.ingest("docs", "a", "amber fact")
        self.retriever.prepare(["docs"])
        other = HybridRetriever(self.store, encoder=FakeEncoder(), fingerprint="fake-v2")
        self.assertEqual(other.search("nonliteralquery", ["docs"]), [])
        self.assertEqual(other.stats["missing_chunks"], 1)

    def test_embedding_limits_and_oversized_coverage_are_explicit(self):
        with self.store.db:
            self.store.ingest("docs", "big", "amber " * 1000)
            self.store.ingest("docs", "one", "amber one")
            self.store.ingest("docs", "two", "amber two")
        with self.assertRaisesRegex(StratumError, "chunk limit"):
            self.retriever.prepare(["docs"], max_chunks=1)
        stats = self.retriever.prepare(["docs"])
        self.assertEqual(stats["skipped_oversized_chunks"], 1)
        self.assertEqual(stats["embedded_chunks"], 2)

    def test_streaming_topk_matches_brute_force_and_bounds_working_set(self):
        import numpy as np
        rng = np.random.default_rng(71)
        expected = []
        with self.store.db:
            for index in range(777):
                self.store.ingest('bulk', str(index), f'unique fact {index}')
            rows = list(self.store.db.execute("SELECT c.id FROM chunks c JOIN sources s ON s.id=c.source WHERE s.scope='bulk' ORDER BY c.id"))
            for row in rows:
                vector = rng.random(2).astype('<f4')
                vector /= np.linalg.norm(vector)
                self.store.db.execute('INSERT INTO embeddings VALUES(?,?,?)', (row[0],self.retriever.fingerprint,vector.tobytes()))
                if vector[0] >= 0.5:
                    expected.append((float(vector[0]),row[0]))
        expected = [cid for _,cid in sorted(expected,key=lambda pair:(-pair[0],pair[1]))[:23]]
        result = self.retriever.search('nonliteralquery',['bulk'],23)
        self.assertEqual([row['id'] for row in result],expected)
        self.assertEqual(self.retriever.stats['indexed_chunks'],777)
        self.assertLessEqual(self.retriever.stats['max_scoring_batch'],128)
        self.assertLessEqual(self.retriever.stats['max_retained_candidates'],23)
        self.assertEqual(self.retriever.stats['dense_texts_loaded'],23)
        self.assertTrue(all('text' in row for row in result))

    def test_equal_scores_have_deterministic_id_order(self):
        with self.store.db:
            for index in range(300):
                self.store.ingest('ties',str(index),'amber value '+str(index))
        self.retriever.prepare(['ties'])
        first = self.retriever.search('nonliteralquery',['ties'],11)
        second = self.retriever.search('nonliteralquery',['ties'],11)
        wanted = [row[0] for row in self.store.db.execute("SELECT c.id FROM chunks c JOIN sources s ON s.id=c.source WHERE s.scope='ties' ORDER BY c.id LIMIT 11")]
        self.assertEqual([row['id'] for row in first],wanted)
        self.assertEqual([row['id'] for row in second],wanted)

    def test_corrupt_vectors_fail_closed_and_no_vector_needs_no_encoder_call(self):
        with self.store.db:
            self.store.ingest('bad','a','amber content')
        self.assertEqual(self.retriever.search('nonliteralquery',['bad']),[])
        self.assertEqual(self.retriever.stats['local_embedding_calls'],0)
        self.retriever.prepare(['bad'])
        with self.store.db:
            self.store.db.execute('UPDATE embeddings SET vector=?',(b'broken',))
        with self.assertRaisesRegex(StratumError,'shape or value'):
            self.retriever.search('nonliteralquery',['bad'])

    def test_nonfinite_query_vector_is_rejected(self):
        class BrokenQuery(FakeEncoder):
            def query_embed(self, text):
                return iter([[float('nan'),0.]])
        from stratum.semantic import HybridRetriever
        broken = HybridRetriever(self.store,encoder=BrokenQuery(),fingerprint='bad-query')
        with self.store.db:
            self.store.ingest('docs','one','amber')
        broken.prepare(['docs'])
        with self.assertRaisesRegex(StratumError,'shape or value'):
            broken.search('nonliteralquery',['docs'])


if __name__ == "__main__":
    unittest.main()
