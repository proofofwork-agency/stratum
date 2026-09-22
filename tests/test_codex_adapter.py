import json
import unittest
from unittest.mock import patch

from stratum.codex_adapter import infer
from stratum.core import StratumError


class CodexAdapterTest(unittest.TestCase):
    def events(self):
        return [
            {'type':'thread.started','thread_id':'example'},
            {'type':'turn.started'},
            {'type':'item.completed','item':{'id':'1','type':'agent_message','text':'{"action":"abstain","usage":{"fabricated":true}}'}},
            {'type':'turn.completed','usage':{'input_tokens':12,'cached_input_tokens':4,'output_tokens':3}},
        ]

    def call(self, events):
        raw = {'stdout':'\n'.join(json.dumps(e) for e in events),'stderr':'','exit_code':0,
               'timed_out':False,'output_limit_exceeded':False,'latency_ms':1}
        with patch('stratum.codex_adapter.shutil.which', return_value='/trusted/codex'), patch('stratum.codex_adapter.command', return_value=raw) as command:
            result = infer({'objective':'only provided evidence'}, model='fixed-test-model')
            argv, cwd, timeout, prompt = command.call_args.args
            self.assertIn('--ignore-user-config', argv)
            self.assertIn('--ephemeral', argv)
            self.assertIn('read-only', argv)
            self.assertIn('fixed-test-model', argv)
            return result

    def test_success_usage_is_transport_reported_not_model_authored(self):
        result = self.call(self.events())
        self.assertEqual(result['usage']['raw']['input_tokens'], 12)
        self.assertNotIn('fabricated', result['usage'])
        self.assertIsNone(result['usage']['provider_requests'])
        self.assertIsNone(result['usage']['billed_cost_usd'])

    def test_tool_events_multiple_turns_and_errors_rejected(self):
        for extra in [
            {'type':'item.started','item':{'type':'command_execution','command':'read-secret'}},
            {'type':'turn.completed','usage':{}},
            {'type':'error','message':'failed'},
            {'type':'turn.failed','error':{'message':'failed'}},
        ]:
            with self.assertRaises(StratumError):
                self.call([*self.events(),extra])

    def test_malformed_unknown_and_missing_usage_rejected(self):
        for extra in [None, [], 1, {'type':'item.completed','item':[]}, {'type':'future.tool.execution'}]:
            with self.assertRaises(StratumError):
                self.call([*self.events(),extra])
        for usage in [None, {}, {'input_tokens':True,'output_tokens':1}, {'input_tokens':-1,'output_tokens':1}]:
            events = self.events()
            events[-1]['usage'] = usage
            with self.assertRaises(StratumError):
                self.call(events)


if __name__ == '__main__':
    unittest.main()
