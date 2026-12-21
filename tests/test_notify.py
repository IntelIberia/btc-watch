import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from btc_watch import notify

EVENT = {"kind": "new", "txid": "ab" * 32, "amount_btc": "+0.00150000", "label": "case"}


class TestNotify(unittest.TestCase):
    def test_run_command_gets_env(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "out.txt")
            script = os.path.join(d, "hook.py")
            with open(script, "w") as f:
                f.write("import os, sys\n"
                        "open(sys.argv[1], 'w').write(os.environ['BTCW_TXID'] + ' ' + "
                        "os.environ['BTCW_AMOUNT_BTC'])\n")
            cmd = '"%s" "%s" "%s"' % (sys.executable, script, out)
            self.assertIsNone(notify.run_command(cmd, EVENT))
            with open(out) as f:
                self.assertEqual(f.read(), "ab" * 32 + " +0.00150000")

    def test_run_command_missing_binary(self):
        self.assertIsNotNone(notify.run_command("no-existe-este-binario-xyz", EVENT))

    def test_bad_command_does_not_crash(self):
        for cmd in ("", "   ", '"unterminated'):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(notify.run_command(cmd, EVENT))

    def test_nonzero_command_is_reported(self):
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=7)):
            self.assertIn("status 7", notify.run_command("notify", EVENT))

    def test_bad_webhook_does_not_crash(self):
        self.assertIsNotNone(notify.post_webhook("not-a-url", EVENT))

    def test_webhook_posts_json(self):
        sent = {}

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def read(self):
                return b"ok"

        def fake_urlopen(req, timeout=None, context=None):
            sent["method"] = req.get_method()
            sent["body"] = json.loads(req.data)
            return Resp()

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            self.assertIsNone(notify.post_webhook("https://hooks.example.invalid/x", EVENT))
        self.assertEqual(sent["method"], "POST")
        self.assertEqual(sent["body"]["txid"], "ab" * 32)


if __name__ == "__main__":
    unittest.main()
