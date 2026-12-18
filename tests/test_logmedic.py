import json
import os
import subprocess
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from logmedic import diagnose  # noqa: E402
from logmedic.core import parse_model_output  # noqa: E402
from logmedic.web import make_handler  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class DemoBackendTest(unittest.TestCase):
    def test_examples_classify(self):
        expected = {
            "db-connection-pool.log": "db_connection_pool_exhaustion",
            "k8s-oomkilled.log": "kubernetes_oomkilled",
            "redis-eviction.log": "redis_eviction_or_miss_storm",
            "kafka-lag.log": "kafka_consumer_lag",
        }
        for name, category in expected.items():
            with self.subTest(name=name):
                result = diagnose((EXAMPLES / name).read_text(), backend="demo")
                self.assertEqual(result.category, category)
                self.assertEqual(result.mode, "demo")
                self.assertTrue(result.root_cause)
                self.assertTrue(result.mitigation)
                self.assertTrue(result.verification)

    def test_unknown_log(self):
        result = diagnose("INFO service started, all good", backend="demo")
        self.assertEqual(result.category, "unknown")
        self.assertIn("demo mode", result.render())


class ParseTest(unittest.TestCase):
    def test_four_sections(self):
        text = (
            "Root cause: Pool exhausted.\n"
            "Evidence:\n- waiting=137\n- active=50/50\n"
            "Immediate mitigation:\n- Shed traffic\n"
            "Verification:\n- Latency recovers\n"
        )
        result = parse_model_output(text, mode="local")
        self.assertEqual(result.root_cause, "Pool exhausted.")
        self.assertEqual(result.evidence, ["waiting=137", "active=50/50"])
        self.assertEqual(result.mitigation, ["Shed traffic"])
        self.assertEqual(result.verification, ["Latency recovers"])

    def test_unstructured_fallback(self):
        result = parse_model_output("something broke", mode="api")
        self.assertEqual(result.root_cause, "something broke")


class CliTest(unittest.TestCase):
    def test_cli_json(self):
        env = {**os.environ,
               "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
        proc = subprocess.run(
            [sys.executable, "-m", "logmedic", "diagnose",
             str(EXAMPLES / "kafka-lag.log"), "--backend", "demo", "--json"],
            capture_output=True, text=True, env=env, check=True)
        data = json.loads(proc.stdout)
        self.assertEqual(data["category"], "kafka_consumer_lag")


class WebTest(unittest.TestCase):
    def test_api_diagnose(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler("demo"))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/diagnose",
                data=json.dumps(
                    {"log": (EXAMPLES / "k8s-oomkilled.log").read_text()}
                ).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.load(resp)
            self.assertEqual(data["category"], "kubernetes_oomkilled")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/",
                                        timeout=5) as resp:
                self.assertIn(b"LogMedic", resp.read())
        finally:
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
