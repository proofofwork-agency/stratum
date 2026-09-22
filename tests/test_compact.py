from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from stratum.compact import LocalIds
from stratum.core import StratumError, digest, dump
from stratum.coding import PROTOCOL, prepare_edits
from stratum.model import chat
from stratum.codex_adapter import infer


class CompactTest(unittest.TestCase):
    def setUp(self):
        self.ref = digest('evidence')
        self.version = digest('return a - b\n')
        self.packet = {'objective':'Fix addition', 'evidence':[{'ref':self.ref,'version':self.version,
                       'path':'main.py','text':'return a - b\n'}],
                       'decisions':[{'name':'prior','value':'Literal r1 v1 '+self.ref,'refs':[self.ref]}],
                       'state':{'current_versions':{'main.py':self.version, 'new.py':None}},'response':PROTOCOL}

    def test_typed_roundtrip_preserves_source_and_original_packet(self):
        original = deepcopy(self.packet)
        codec = LocalIds(self.packet)
        evidence = codec.packet['evidence'][0]
        self.assertEqual(self.packet, original)
        self.assertEqual(evidence['text'], original['evidence'][0]['text'])
        self.assertEqual(codec.packet['decisions'][0]['value'], original['decisions'][0]['value'])
        self.assertEqual(evidence['ref'], codec.packet['decisions'][0]['refs'][0])
        self.assertEqual(evidence['version'], codec.packet['state']['current_versions']['main.py'])
        raw = {'action':'edit','edits':[{'path':'main.py','version':evidence['version'],'find':'return a - b','replace':'return a + b'}]}
        restored = codec.restore(raw)
        self.assertEqual(restored['edits'][0]['version'], self.version)
        self.assertEqual(raw['edits'][0]['version'], evidence['version'])
        self.assertEqual(codec.stats['ref_ids'], 1)
        self.assertEqual(codec.stats['version_ids'], 1)
        self.assertEqual(codec.stats['sent_bytes'], len(dump(codec.packet).encode()))

    def test_citations_observations_and_null_new_versions(self):
        codec = LocalIds(self.packet)
        alias = codec.packet['evidence'][0]['ref']
        value = {'action':'advance','query':'next file','observations':[{'name':'x','value':'Keep '+alias+' literal','citations':[alias]}]}
        restored = codec.restore(value)
        self.assertEqual(restored['observations'][0]['citations'], [self.ref])
        self.assertEqual(restored['observations'][0]['value'], value['observations'][0]['value'])
        self.assertEqual(codec.restore({'action':'answer','answer':'literal '+alias,'citations':[alias]})['citations'], [self.ref])
        self.assertIsNone(codec.restore({'edits':[{'version':None}]})['edits'][0]['version'])

    def test_unknown_wrong_type_and_different_request_ids_rejected(self):
        codec = LocalIds(self.packet)
        other = LocalIds({**self.packet,'objective':'Different objective'})
        for citation in ['r999',codec.packet['evidence'][0]['version'], other.packet['evidence'][0]['ref'], self.ref]:
            with self.assertRaises(StratumError):
                codec.restore({'citations':[citation]})
        for reply in [{'citations':'not-list'}, {'observations':[None]}, {'edits':'not-list'}, {'edits':[None]}]:
            with self.assertRaises(StratumError):
                codec.restore(reply)

    def test_full_version_checks_still_reject_changed_source(self):
        codec = LocalIds(self.packet)
        reply = codec.restore({'edits':[{'path':'main.py','version':codec.packet['state']['current_versions']['main.py'],
                                        'find':'return a - b','replace':'return a + b'}]})
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root/'main.py').write_text('return a - b\n')
            self.assertEqual(prepare_edits(root,reply['edits'],['main.py'])[0][1], b'return a + b\n')
            (root/'main.py').write_text('return a - b # changed\n')
            with self.assertRaises(StratumError):
                prepare_edits(root,reply['edits'],['main.py'])

    def test_http_sends_short_ids_and_returns_full_refs_with_usage(self):
        def provider(url,key,body,timeout):
            packet = json.loads(body['messages'][1]['content'])
            self.assertNotEqual(packet['evidence'][0]['ref'], self.ref)
            return {'choices':[{'finish_reason':'stop','message':{'content':dump({'action':'answer','answer':'done',
                    'citations':[packet['evidence'][0]['ref']]})}}], 'usage':{'prompt_tokens':123,'completion_tokens':12}}
        with patch('stratum.model.post_json',side_effect=provider):
            result = chat(self.packet,{'model':'fixture','endpoint':'https://example.invalid','compact_ids':True}, {'STRATUM_MODEL_KEY':'fixture'})
        self.assertEqual(result['citations'], [self.ref])
        self.assertEqual(result['usage']['input_tokens'], 123)
        self.assertTrue(result['usage']['transport']['active'])

    def test_cli_uses_same_codec_and_keeps_transport_usage(self):
        def command(argv,cwd,timeout,prompt):
            packet = json.loads(prompt.split('\n',1)[1])
            answer = {'action':'answer','answer':'done','citations':[packet['evidence'][0]['ref']]}
            events = [{'type':'item.completed','item':{'type':'agent_message','text':dump(answer)}},
                      {'type':'turn.completed','usage':{'input_tokens':123,'output_tokens':12}}]
            return {'stdout':'\n'.join(map(dump,events)),'stderr':'','exit_code':0,'timed_out':False,'output_limit_exceeded':False,'latency_ms':1}
        with patch('stratum.codex_adapter.shutil.which',return_value='/trusted/codex'), patch('stratum.codex_adapter.command',side_effect=command):
            result = infer(self.packet,compact_ids=True)
        self.assertEqual(result['citations'], [self.ref])
        self.assertEqual(result['usage']['raw']['input_tokens'], 123)
        self.assertTrue(result['usage']['transport']['active'])

    def test_invalid_identifier_or_configuration_rejected_before_http(self):
        with self.assertRaises(StratumError):
            LocalIds({'evidence':[{'ref':'already-short'}]})
        with patch('stratum.model.post_json') as network:
            with self.assertRaises(StratumError):
                chat({}, {'model':'fixture','endpoint':'https://example.invalid','compact_ids':'false'}, {'STRATUM_MODEL_KEY':'fixture'})
            network.assert_not_called()

    def test_malformed_structures_and_double_encoding_fail_closed(self):
        for packet in [[], {'evidence':None}, {'evidence':[None]}, {'decisions':[{}]}, {'state':None},
                       {'state':{'current_versions':[]}}, {**self.packet,'id_contract':'retain this contract'}]:
            with self.assertRaises(StratumError):
                LocalIds(packet)
        with self.assertRaises(StratumError):
            LocalIds(LocalIds(self.packet).packet)
        with self.assertRaises(StratumError):
            LocalIds(self.packet).restore([])


if __name__ == '__main__':
    unittest.main()
