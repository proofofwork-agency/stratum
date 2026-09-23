import hashlib
import json
import unittest

from stratum.omp_adapter import complete_sources, parse_omp_events


class OmpAdapterTests(unittest.TestCase):
    def test_only_complete_versioned_source_can_be_replaced(self):
        body = 'def run(x):\n    return x\n'
        version = hashlib.sha256(body.encode()).hexdigest()
        packet = {'state': {'current_versions': {'api.py': version}},
                  'evidence': [{'path': 'api.py', 'lines': [1, 2], 'version': version,
                                'line_endings': 'LF', 'text_format': 'numbered_lines',
                                'text': '1: def run(x):\n2:     return x'}]}
        self.assertEqual(complete_sources(packet), {'api.py': body})
        packet['evidence'][0]['text'] = '1: def run(x):'
        self.assertEqual(complete_sources(packet), {})
        packet['evidence'][0].pop('text_format')
        packet['evidence'][0]['text'] = body.rstrip('\n')
        self.assertEqual(complete_sources(packet), {'api.py': body})

    def test_exact_model_and_single_finished_turn_are_required(self):
        message = {'role': 'assistant', 'provider': 'zai', 'model': 'glm-5.3-flash',
                   'stopReason': 'stop', 'content': [{'type': 'text', 'text': '{"files":{"api.py":"ok"}}'}],
                   'usage': {'totalTokens': 77}}
        raw = json.dumps({'type': 'message_end', 'message': message})
        self.assertEqual(parse_omp_events(raw, 'zai', 'glm-5.3-flash')[0], {'api.py': 'ok'})
        with self.assertRaises(ValueError):
            parse_omp_events(raw, 'openrouter', 'glm-5.3-flash')
        self.assertEqual(parse_omp_events(raw + '\n' + raw, 'zai', 'glm-5.3-flash')[1]['totalTokens'], 154)
        with self.assertRaisesRegex(ValueError, 'tool call'):
            parse_omp_events(raw + '\n' + json.dumps({'type': 'tool_execution_start', 'toolName': 'bash'}),
                             'zai', 'glm-5.3-flash')


if __name__ == '__main__':
    unittest.main()
