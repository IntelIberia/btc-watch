"""Bitcoin address validation (base58check and bech32/bech32m).

No dependencies; follows BIP-173 and BIP-350.
"""

import hashlib

B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
BECH32_CONST = 1
BECH32M_CONST = 0x2BC830A3

# base58 version byte -> (network, type)
B58_VERSIONS = {
    0x00: ("mainnet", "p2pkh"),
    0x05: ("mainnet", "p2sh"),
    0x6F: ("testnet", "p2pkh"),
    0xC4: ("testnet", "p2sh"),
}

HRP_NETWORKS = {"bc": "mainnet", "tb": "testnet", "bcrt": "regtest"}


class AddressError(ValueError):
    pass


def _b58decode(s):
    n = 0
    for ch in s:
        idx = B58_ALPHABET.find(ch)
        if idx < 0:
            raise AddressError("invalid base58 character: %r" % ch)
        n = n * 58 + idx
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    pad = len(s) - len(s.lstrip("1"))
    return b"\x00" * pad + raw


def _check_base58(addr):
    raw = _b58decode(addr)
    if len(raw) != 25:
        raise AddressError("wrong length")
    payload, checksum = raw[:-4], raw[-4:]
    if hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4] != checksum:
        raise AddressError("bad base58 checksum")
    version = payload[0]
    if version not in B58_VERSIONS:
        raise AddressError("unknown version byte: 0x%02x" % version)
    network, kind = B58_VERSIONS[version]
    return {"address": addr, "network": network, "type": kind}


def _polymod(values):
    gen = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ v
        for i in range(5):
            chk ^= gen[i] if ((top >> i) & 1) else 0
    return chk


def _hrp_expand(hrp):
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def _convertbits(data, frombits, tobits):
    acc = 0
    bits = 0
    out = []
    maxv = (1 << tobits) - 1
    for value in data:
        acc = (acc << frombits) | value
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            out.append((acc >> bits) & maxv)
    # no padding allowed: leftover bits must be zero
    if bits >= frombits or ((acc << (tobits - bits)) & maxv):
        raise AddressError("invalid padding")
    return out


def _check_bech32(addr):
    if addr.lower() != addr and addr.upper() != addr:
        raise AddressError("mixed upper and lower case")
    addr = addr.lower()
    pos = addr.rfind("1")
    if pos < 1 or pos + 7 > len(addr) or len(addr) > 90:
        raise AddressError("malformed bech32")
    hrp = addr[:pos]
    if hrp not in HRP_NETWORKS:
        raise AddressError("unknown prefix: %s" % hrp)
    try:
        data = [BECH32_CHARSET.index(c) for c in addr[pos + 1:]]
    except ValueError:
        raise AddressError("invalid bech32 character")
    const = _polymod(_hrp_expand(hrp) + data)
    if const not in (BECH32_CONST, BECH32M_CONST):
        raise AddressError("bad bech32 checksum")
    data = data[:-6]
    if not data:
        raise AddressError("missing witness version")
    witver = data[0]
    if witver > 16:
        raise AddressError("invalid witness version")
    program = _convertbits(data[1:], 5, 8)
    if len(program) < 2 or len(program) > 40:
        raise AddressError("witness program has wrong length")
    # v0 uses bech32, v1+ uses bech32m (BIP-350)
    if witver == 0 and const != BECH32_CONST:
        raise AddressError("v0 must use bech32")
    if witver != 0 and const != BECH32M_CONST:
        raise AddressError("v1+ must use bech32m")
    if witver == 0:
        if len(program) == 20:
            kind = "p2wpkh"
        elif len(program) == 32:
            kind = "p2wsh"
        else:
            raise AddressError("v0 program has wrong length")
    elif witver == 1 and len(program) == 32:
        kind = "p2tr"
    else:
        kind = "segwit-v%d" % witver
    return {"address": addr, "network": HRP_NETWORKS[hrp], "type": kind}


def validate(addr):
    """Return a dict with network and type, or raise AddressError."""
    addr = addr.strip()
    if not addr:
        raise AddressError("empty address")
    low = addr.lower()
    if low.startswith(("bc1", "tb1", "bcrt1")):
        return _check_bech32(addr)
    return _check_base58(addr)


def is_valid(addr):
    try:
        validate(addr)
        return True
    except AddressError:
        return False
