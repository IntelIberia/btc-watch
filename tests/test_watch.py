import io
import json
import os
import tempfile
import unittest
from unittest import mock

from btc_watch import cli, core, state
from btc_watch.api import ApiError, EsploraClient

ADDR = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
OTHER = "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"


def tx(txid, delta_in=0, delta_out=0, confirmed=False, height=None):
    vin, vout = [], []
    if delta_out:
        vin.append({"prevout": {"scriptpubkey_address": ADDR, "value": delta_out}})
        vout.append({"scriptpubkey_address": OTHER, "value": delta_out - 500})
    if delta_in:
        vin.append({"prevout": {"scriptpubkey_address": OTHER, "value": delta_in + 500}})
        vout.append({"scriptpubkey_address": ADDR, "value": delta_in})
    st = {"confirmed": confirmed}
    if confirmed:
        st["block_height"] = height
    return {"txid": txid, "vin": vin, "vout": vout, "status": st}


class FakeClient:
    base = "https://example.invalid/api"

    def __init__(self, pages):
        self.pages = list(pages)

    def txs(self, addr):
        page = self.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return page


class TestCore(unittest.TestCase):
    def test_summarize(self):
        data = {
            "address": ADDR,
            "chain_stats": {"funded_txo_sum": 150000, "spent_txo_sum": 50000, "tx_count": 3},
            "mempool_stats": {"funded_txo_sum": 2000, "spent_txo_sum": 0, "tx_count": 1},
        }
        s = core.summarize(data)
        self.assertEqual(s["balance"], 100000)
        self.assertEqual(s["mempool_balance"], 2000)
        self.assertEqual(s["tx_count"], 3)

    def test_tx_delta(self):
        self.assertEqual(core.tx_delta(tx("a", delta_in=1234), ADDR), 1234)
        self.assertEqual(core.tx_delta(tx("b", delta_out=9000), ADDR), -9000)

    def test_fmt(self):
        self.assertEqual(core.fmt_btc(150000, sign=True), "+0.00150000")
        self.assertEqual(core.fmt_btc(-1, sign=True), "-0.00000001")


class TestPoll(unittest.TestCase):
    def run_polls(self, pages, n):
        client = FakeClient(pages)
        st = {"addresses": {}}
        lines, all_events = [], []
        for _ in range(n):
            all_events.append(cli.poll_once(client, [(ADDR, "donations")], st,
                                            out=lines.append, pause=0))
        return st, lines, all_events

    def test_baseline_then_new_then_confirmed(self):
        old = tx("aa" * 32, delta_in=5000, confirmed=True, height=870000)
        new = tx("bb" * 32, delta_in=150000)
        new_conf = tx("bb" * 32, delta_in=150000, confirmed=True, height=875001)
        st, lines, events = self.run_polls(
            [[old], [new, old], [new_conf, old]], 3)
        self.assertEqual(events[0], [])          # first pass: baseline only
        self.assertIn("baseline: 1 txs", lines[0])
        self.assertEqual(len(events[1]), 1)
        self.assertEqual(events[1][0]["kind"], "new")
        self.assertEqual(events[1][0]["amount_btc"], "+0.00150000")
        self.assertIn("IN", lines[1])
        self.assertIn("unconfirmed", lines[1])
        self.assertEqual(events[2][0]["kind"], "confirmed")
        self.assertIn("block 875001", lines[2])
        self.assertTrue(st["addresses"][ADDR]["txs"]["bb" * 32])

    def test_outgoing(self):
        old = tx("aa" * 32, delta_in=5000, confirmed=True, height=1)
        out = tx("cc" * 32, delta_out=4000)
        _, lines, events = self.run_polls([[old], [out, old]], 2)
        self.assertEqual(events[1][0]["direction"], "out")
        self.assertIn("OUT", lines[1])

    def test_api_error_keeps_state(self):
        old = tx("aa" * 32, delta_in=5000, confirmed=True, height=1)
        with mock.patch("sys.stderr", new=io.StringIO()):
            st, _, events = self.run_polls([[old], ApiError("down", 503)], 2)
        self.assertEqual(events[1], [])
        self.assertIn("aa" * 32, st["addresses"][ADDR]["txs"])


class TestStateFiles(unittest.TestCase):
    def test_bad_state_and_missing_watchlist_have_clean_errors(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            for content in ('{', '[]', '{"addresses": []}',
                            '{"addresses": {"a": null}}',
                            '{"addresses": {"a": {"txs": {"x": "false"}}}}'):
                with self.subTest(content=content):
                    with open(path, "w") as f:
                        f.write(content)
                    with mock.patch("sys.stdout", io.StringIO()), \
                            mock.patch("sys.stderr", io.StringIO()):
                        self.assertEqual(cli.main(["watch", ADDR, "--once", "--state", path]), 2)
            with mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(cli.main(["info", "-w", os.path.join(d, "missing")]), 2)

    def test_roundtrip_and_watchlist(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.json")
            self.assertEqual(state.load(p)["addresses"], {})
            state.save(p, {"addresses": {ADDR: {"txs": {"x": True}}}})
            self.assertTrue(state.load(p)["addresses"][ADDR]["txs"]["x"])
            wl = os.path.join(d, "wl.txt")
            with open(wl, "w") as f:
                f.write("# comment\n%s  # donations\n\n%s\n" % (ADDR, OTHER))
            self.assertEqual([(a, l) for a, l, _ in state.read_watchlist(wl)],
                             [(ADDR, "donations"), (OTHER, "")])


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class TestHttp(unittest.TestCase):
    def test_bad_json_shapes_are_api_errors(self):
        cases = [("address", []), ("address", {"chain_stats": None}),
                 ("address", {"mempool_stats": {"tx_count": "1"}}),
                 ("txs", {}), ("txs", [None]), ("txs", [{"status": {}}]),
                 ("txs", [{"txid": "x", "status": {"confirmed": "false"}}]),
                 ("txs", [{"txid": "x", "vout": [None]}]),
                 ("txs", [{"txid": "x", "vin": [{"prevout": "bad"}]}]),
                 ("txs", [{"txid": "x", "vout": [{"value": "1"}]}])]
        client = EsploraClient()
        for method, data in cases:
            with self.subTest(method=method, data=data), \
                    mock.patch.object(client, "_get", return_value=data):
                with self.assertRaises(ApiError):
                    getattr(client, method)(ADDR)

    def test_read_timeout_becomes_api_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(ApiError):
                EsploraClient().address(ADDR)

    def test_failed_watch_once_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")), \
                    mock.patch("sys.stdout", io.StringIO()), \
                    mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(cli.main(["watch", ADDR, "--once", "--state", path]), 1)
            self.assertEqual(state.load(path)["addresses"], {})

    def test_client_sends_user_agent(self):
        seen = {}

        def fake_urlopen(req, timeout=None, context=None):
            seen["url"] = req.full_url
            seen["ua"] = req.get_header("User-agent")
            return FakeResponse(json.dumps({"address": ADDR}).encode())

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            c = EsploraClient("https://blockstream.info/api/")
            self.assertEqual(c.address(ADDR)["address"], ADDR)
        self.assertEqual(seen["url"], "https://blockstream.info/api/address/" + ADDR)
        self.assertEqual(seen["ua"], "btc-watch/1.0")

    def test_watch_once_with_watchlist(self):
        pages = [[tx("aa" * 32, delta_in=5000, confirmed=True, height=1)]]

        def fake_urlopen(req, timeout=None, context=None):
            return FakeResponse(json.dumps(pages[0]).encode())

        with tempfile.TemporaryDirectory() as d:
            wl = os.path.join(d, "wl.txt")
            with open(wl, "w") as f:
                f.write(ADDR + " # case-123\n")
            sp = os.path.join(d, "state.json")
            out = io.StringIO()
            with mock.patch("urllib.request.urlopen", fake_urlopen), \
                    mock.patch("sys.stdout", out):
                rc = cli.main(["watch", "-w", wl, "--state", sp, "--once"])
            self.assertEqual(rc, 0)
            self.assertIn("case-123", out.getvalue())
            with open(sp) as f:
                self.assertEqual(json.load(f)["addresses"][ADDR]["label"], "case-123")

    def test_interval_minimum(self):
        with mock.patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(cli.main(["watch", ADDR, "-i", "1", "--once"]), 2)


if __name__ == "__main__":
    unittest.main()
