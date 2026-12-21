import os
import tempfile
import unittest

from btc_watch import core, state


class TestPrune(unittest.TestCase):
    def test_saving_state_preserves_pruning_order(self):
        prev = {"txs": {"%064x" % i: True for i in reversed(range(core.MAX_SEEN))}}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "state.json")
            state.save(path, {"addresses": {"address": prev}})
            loaded = state.load(path)["addresses"]["address"]
        _, updated = core.diff_txs([{"txid": "f" * 64}], loaded)
        self.assertNotIn("%064x" % (core.MAX_SEEN - 1), updated["txs"])
        self.assertIn("%064x" % 0, updated["txs"])

    def test_state_is_capped(self):
        prev = {"txs": {"%064x" % i: True for i in range(core.MAX_SEEN)}}
        page = [{"txid": "f" * 64, "status": {"confirmed": False}}]
        events, new_state = core.diff_txs(page, prev)
        self.assertEqual(len(events), 1)
        self.assertEqual(len(new_state["txs"]), core.MAX_SEEN)
        self.assertIn("f" * 64, new_state["txs"])
        self.assertNotIn("%064x" % 0, new_state["txs"])  # the oldest one is dropped


if __name__ == "__main__":
    unittest.main()
