from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest

from stratum.core import StratumError
from stratum.model import chat, post_json, usage_record
from stratum.compact import LocalIds
from stratum.core import digest


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.received = []
        self.status = 200
        self.response = {"id": "fake-http-receipt", "model": "local-test-double",
                         "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"action": "abstain", "reason": "test", "usage": "forged"})}}],
                         "usage": {"prompt_tokens": 100, "completion_tokens": 10, "prompt_cache_hit_tokens": 40}}
        case = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_POST(self):
                case.received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(case.status)
                if case.status == 302:
                    self.send_header("Location", "/redirected")
                self.end_headers()
                self.wfile.write(json.dumps(case.response).encode())
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        self.thread.start()
        self.config = {"endpoint": f"http://127.0.0.1:{self.server.server_port}/chat/completions", "model": "test", "max_output_tokens": 100}

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_real_http_contract_preserves_reported_usage_not_model_claim(self):
        result = chat({"objective": "amber"}, self.config, {"STRATUM_MODEL_KEY": "test-only"})
        self.assertEqual(result["usage"]["input_tokens"], 100)
        self.assertEqual(result["usage"]["provider_calls"], 1)
        self.assertIsNone(result["usage"]["estimated_cost_usd"])
        self.assertEqual(self.received[0]["max_tokens"], 100)
        self.assertEqual(len(self.received[0]["messages"]), 2)
        self.assertEqual(self.received[0]["response_format"], {"type": "json_object"})

    def test_missing_credentials_and_bad_prices_fail_before_network(self):
        with self.assertRaisesRegex(StratumError, "credential"):
            chat({}, self.config, {})
        with self.assertRaisesRegex(StratumError, "prices"):
            chat({}, {**self.config, "prices": {"input_per_million": 0}}, {"STRATUM_MODEL_KEY": "test"})
        self.assertEqual(self.received, [])

    def test_no_retry_on_provider_error_or_redirect(self):
        for status in (429, 500, 302):
            self.status = status
            before = len(self.received)
            with self.assertRaisesRegex(StratumError, str(status)):
                chat({}, self.config, {"STRATUM_MODEL_KEY": "test"})
            self.assertEqual(len(self.received) - before, 1)

    def test_truncated_model_json_fails_and_preserves_usage(self):
        self.response["choices"][0]["finish_reason"] = "length"
        with self.assertRaisesRegex(StratumError, "input_tokens"):
            chat({}, self.config, {"STRATUM_MODEL_KEY": "test"})

    def test_cache_and_unknown_usage_cost_accounting(self):
        # Arbitrary fixture prices, NOT current vendor prices.
        prices = {"input_per_million": 1, "cached_input_per_million": .1, "output_per_million": 2}
        record = usage_record(self.response, prices)
        self.assertAlmostEqual(record["estimated_cost_usd"], .000084)
        self.assertIsNone(usage_record({}, prices)["estimated_cost_usd"])
        self.response["usage"]["prompt_cache_hit_tokens"] = 101
        self.assertIsNone(usage_record(self.response, prices)["estimated_cost_usd"])

    def test_plain_remote_http_refused_before_network(self):
        with self.assertRaisesRegex(StratumError, "HTTPS"):
            post_json("http://example.com", "test", {})

    def test_compact_ids_real_http_and_bad_alias_retains_usage_in_error(self):
        packet = {'evidence':[{'ref':digest('source'), 'version':digest('version'), 'text':'literal source'}]}
        alias = LocalIds(packet).packet['evidence'][0]['ref']
        self.response['choices'][0]['message']['content'] = json.dumps({'action':'answer','answer':'done','citations':[alias]})
        config = {**self.config, 'compact_ids':True}
        result = chat(packet, config, {'STRATUM_MODEL_KEY':'test-only'})
        self.assertEqual(result['citations'], [digest('source')])
        sent = json.loads(self.received[-1]['messages'][1]['content'])
        self.assertEqual(sent['evidence'][0]['ref'], alias)
        self.assertEqual(sent['evidence'][0]['text'], 'literal source')
        self.response['choices'][0]['message']['content'] = json.dumps({'action':'answer','answer':'done','citations':['unknown']})
        with self.assertRaisesRegex(StratumError, 'input_tokens'):
            chat(packet, config, {'STRATUM_MODEL_KEY':'test-only'})
        self.assertEqual(len(self.received), 2)


if __name__ == "__main__":
    unittest.main()
