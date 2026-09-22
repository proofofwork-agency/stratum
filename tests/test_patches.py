import difflib
from pathlib import Path
import random
import tempfile
import unittest

from stratum.coding import prepare_edits
from stratum.compiler import Compiler
from stratum.compact import LocalIds
from stratum.core import StratumError, digest
from stratum.patches import apply_hunks, require_visible
from stratum.store import Store


class UnifiedTest(unittest.TestCase):
    def test_numbered_evidence_retains_endings_metadata_within_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            root = base/'repo'
            root.mkdir()
            (root/'a.py').write_bytes(b'VALUE_A = 1\r\nVALUE_B = 2')
            store = Store(base/'state.sqlite')
            try:
                store.index('repo',root)
                compiler = Compiler(store)
                packet = compiler.research('VALUE_A', ['repo'], 2500, numbered_lines=True)
                self.assertLessEqual(packet['stats']['units'], 2500)
                evidence = packet['request']['evidence'][0]
                self.assertEqual(evidence['text'], '1: VALUE_A = 1\n2: VALUE_B = 2')
                self.assertEqual(evidence['line_endings'], ['CRLF','none'])
                self.assertEqual(evidence['version'], digest(b'VALUE_A = 1\r\nVALUE_B = 2'))
                with self.assertRaisesRegex(StratumError, 'boolean'):
                    compiler.research('VALUE_A', ['repo'], numbered_lines=1)
            finally:
                store.close()

    def test_multiple_hunks_use_original_coordinates(self):
        before = 'a\nb\nc\nd\ne\nf\n'
        diff = '@@ -1,2 +1,3 @@\n a\n-b\n+B\n+extra\n@@ -5,2 +6,1 @@\n-e\n f\n'
        after, ranges = apply_hunks(before, diff)
        self.assertEqual(after, 'a\nB\nextra\nc\nd\nf\n')
        self.assertEqual(ranges, [(1,2),(5,6)])

    def test_repeated_text_is_disambiguated_by_exact_location(self):
        after, _ = apply_hunks('same\nsame\nsame\n', '@@ -2 +2 @@\n-same\n+changed\n')
        self.assertEqual(after, 'same\nchanged\nsame\n')

    def test_insertions_empty_files_and_content_deletion(self):
        for before, diff, expected in [
            ('', '@@ -0,0 +1,2 @@\n+a\n+b\n', 'a\nb\n'),
            ('a\n', '@@ -0,0 +1 @@\n+first\n', 'first\na\n'),
            ('a\n', '@@ -1,0 +2 @@\n+last\n', 'a\nlast\n'),
            ('a\n', '@@ -1 +0,0 @@\n-a\n', ''),
        ]:
            self.assertEqual(apply_hunks(before, diff)[0], expected)

    def test_no_newline_markers_and_crlf_preserve_exact_bytes(self):
        diff = '@@ -1 +1 @@\n-old\n\\ No newline at end of file\n+new\n\\ No newline at end of file\n'
        self.assertEqual(apply_hunks('old', diff)[0], 'new')
        self.assertEqual(apply_hunks('old\r\n', '@@ -1 +1 @@\n-old\r\n+new\r\n')[0], 'new\r\n')
        with self.assertRaisesRegex(StratumError, 'context mismatch'):
            apply_hunks('old\r\n', '@@ -1 +1 @@\n-old\n+new\n')
        for original in ['old\r', 'old\u2028next', 'old\vnext']:
            with self.assertRaisesRegex(StratumError, 'line separators'):
                apply_hunks(original, diff)

    def test_malformed_offsets_counts_headers_and_overlap_fail_closed(self):
        invalid = [
            '--- a/file\n+++ b/file\n@@ -1 +1 @@\n-a\n+A\n',
            '@@ -0 +1 @@\n-a\n+A\n',
            '@@ -1 +2 @@\n-a\n+A\n',
            '@@ -1,2 +1 @@\n-a\n+A\n',
            '@@ -1 +1 @@\n-wrong\n+A\n',
            '@@ -1 +1 @@\n a\n',
            '@@ -1 +1 @@\n-a\n+A',
            '@@ -1 +1 @@\n\\ No newline at end of file\n-a\n+A\n',
            '@@ -1 +1 @@\n-a\n+A\n@@ -1 +1 @@\n-a\n+B\n',
            '@@ -1 +1 @@\n-a\n+A\n\\ No newline at end of file\n',
        ]
        for diff in invalid:
            with self.subTest(diff=diff), self.assertRaises(StratumError):
                apply_hunks('a\nb\n', diff)

    def test_visibility_requires_full_range_current_version_and_path(self):
        rows = [{'path':'a.py','version':'v','lines':[1,2]}, {'path':'a.py','version':'v','lines':[3,5]}]
        require_visible([(1,5)], rows, 'a.py', 'v')
        for path, version, ranges in [('b.py','v',[(1,2)]), ('a.py','stale',[(1,2)]), ('a.py','v',[(1,6)])]:
            with self.assertRaisesRegex(StratumError, 'absent'):
                require_visible(ranges, rows, path, version)
        _, ranges = apply_hunks('a\nb\n', '@@ -1,0 +2 @@\n+middle\n')
        self.assertEqual(ranges, [(1,2)])

    def test_batch_validation_never_writes_and_whitelist_stays_enforced(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root/'a.py').write_text('a\n')
            good = {'path':'a.py','version':digest(b'a\n'),'diff':'@@ -1 +1 @@\n-a\n+A\n'}
            with self.assertRaisesRegex(StratumError, 'stale'):
                prepare_edits(root, [{**good,'version':'stale'}], ['a.py'], edit_format='unified')
            (root/'b.py').write_text('b\n')
            bad_context = {'path':'b.py','version':digest(b'b\n'),'diff':'@@ -1 +1 @@\n-wrong\n+B\n'}
            with self.assertRaisesRegex(StratumError, 'context mismatch'):
                prepare_edits(root, [good,bad_context], ['a.py','b.py'], edit_format='unified')
            self.assertEqual((root/'a.py').read_text(), 'a\n')
            self.assertEqual((root/'b.py').read_text(), 'b\n')
            for bad in [{**good,'version':'stale'}, {**good,'path':'verify.py'}, {**good,'path':'../escape'}]:
                with self.assertRaises(StratumError):
                    prepare_edits(root, [good,bad], ['a.py'], edit_format='unified')
                self.assertEqual((root/'a.py').read_text(), 'a\n')
            new = {'path':'new.py','version':None,'diff':'@@ -0,0 +1 @@\n+answer=42\n'}
            self.assertEqual(prepare_edits(root, [new], ['new.py'], edit_format='unified', evidence=[])[0][1], b'answer=42\n')
            self.assertFalse((root/'new.py').exists())

    def test_compact_transport_restores_version_without_touching_hunks(self):
        version = digest(b'a\n')
        codec = LocalIds({'state':{'current_versions':{'a.py':version}}})
        edit = {'path':'a.py','version':codec.maps['version'][version],'diff':'@@ -1 +1 @@\n-a\n+A\n'}
        restored = codec.restore({'edits':[edit]})['edits'][0]
        self.assertEqual(restored, {**edit,'version':version})

    def test_generated_difflib_hunks_match_two_hundred_deterministic_edits(self):
        rng = random.Random(7824)
        for _ in range(200):
            before = [f'line {i % 7}\n' for i in range(rng.randrange(1,80))]
            after = before[:]
            for _ in range(rng.randrange(1,8)):
                pos = rng.randrange(len(after)+1)
                after[pos:pos+rng.randrange(4)] = [f'new {rng.randrange(100)}\n' for _ in range(rng.randrange(4))]
            if before == after:
                continue
            diff = ''.join(list(difflib.unified_diff(before,after,n=rng.randrange(4)))[2:])
            self.assertEqual(apply_hunks(''.join(before),diff)[0], ''.join(after))
