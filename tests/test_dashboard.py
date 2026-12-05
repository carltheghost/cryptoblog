"""Exercise the actual loopback dashboard and control handlers without market access."""

import http.client
from http.server import ThreadingHTTPServer
import json
import threading
import unittest

from kalshibot.webui import server


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.ENGINE._stop = server.SWARM._stop = True
        cls.thread.join(timeout=2)

    def request(self, path, payload=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=2)
        try:
            connection.request("POST" if payload is not None else "GET", path,
                               body=json.dumps(payload).encode() if payload is not None else None,
                               headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_invalid_controls_leave_the_model_and_thread_configuration_unchanged(self):
        for path, engine in (("/api/control", server.ENGINE), ("/api/swarm/control", server.SWARM)):
            before = dict(engine.params)
            for payload in ([], {"cmd": "unknown"}, {"cmd": "set_params", "speed": "Infinity"},
                            {"cmd": "set_params", "contracts": float("nan")},
                            {"cmd": "set_params", "contracts": -1},
                            {"cmd": "set_params", "speed": 10, "signal_edge": 2}):
                with self.subTest(path=path, payload=payload):
                    try:
                        status, body = self.request(path, payload)
                        self.assertEqual(status, 400)
                        self.assertIn("error", json.loads(body))
                        self.assertEqual(engine.params, before)
                    finally:
                        engine.set_params(**before)

    def test_single_and_swarm_pages_keep_working_with_valid_controls(self):
        for path in ("/", "/swarm"):
            status, body = self.request(path)
            self.assertEqual(status, 200)
            self.assertIn(b"<html", body.lower())
        for path, state in (("/api/control", "/api/state"), ("/api/swarm/control", "/api/swarm")):
            self.assertEqual(self.request(path, {"cmd": "set_params", "speed": 10, "signal_edge": 0})[0], 200)
            self.assertEqual(self.request(path, {"cmd": "start"})[0], 200)
            self.assertTrue(json.loads(self.request(state)[1])["running"])
            self.assertEqual(self.request(path, {"cmd": "pause"})[0], 200)
            self.assertFalse(json.loads(self.request(state)[1])["running"])


if __name__ == "__main__":
    unittest.main()
