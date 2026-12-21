import unittest

from btc_watch.address import AddressError, is_valid, validate


class TestAddress(unittest.TestCase):
    def test_base58(self):
        self.assertEqual(validate("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa")["type"], "p2pkh")
        self.assertEqual(validate("3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy")["type"], "p2sh")

    def test_bech32_vectors(self):
        # BIP-173 / BIP-350 test vectors
        cases = {
            "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4": "p2wpkh",
            "bc1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qccfmv3": "p2wsh",
            "bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqzk5jj0": "p2tr",
        }
        for addr, kind in cases.items():
            self.assertEqual(validate(addr)["type"], kind, addr)

    def test_upper_case_normalized(self):
        info = validate("BC1QW508D6QEJXTDG4Y5R3ZARVARY0C5XW7KV8F3T4")
        self.assertEqual(info["address"], "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4")

    def test_testnet(self):
        self.assertEqual(validate("tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx")["network"], "testnet")

    def test_invalid(self):
        bad = [
            "",
            "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNb",           # checksum
            "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t5",   # checksum
            "bc1QW508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4",   # mixed case
            "0OIl-no-base58",
            # v0 encoded with bech32m (BIP-350, must fail)
            "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kemeawh",
            # v1 encoded with bech32 (must fail)
            "bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqh2y7hd",
        ]
        for a in bad:
            self.assertFalse(is_valid(a), a)
        with self.assertRaises(AddressError):
            validate("bc1zzzz")


if __name__ == "__main__":
    unittest.main()
