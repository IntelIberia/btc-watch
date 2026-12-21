"""Persistent state (txs already seen) in a small JSON file."""

import json
import os
import tempfile


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {"version": 1, "addresses": {}}
    if not isinstance(data, dict):
        raise ValueError("state must be a JSON object")
    addresses = data.setdefault("addresses", {})
    if not isinstance(addresses, dict):
        raise ValueError("state addresses must be a JSON object")
    for saved in addresses.values():
        if not isinstance(saved, dict) or not isinstance(saved.get("txs", {}), dict):
            raise ValueError("invalid transaction state")
        if any(not isinstance(v, bool) for v in saved.get("txs", {}).values()):
            raise ValueError("transaction state values must be booleans")
    return data


def save(path, data):
    # atomic write so an interrupted run never leaves a half-written file
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".btc-watch-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def read_watchlist(path):
    """One address per line; anything after '#' is the label."""
    out = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            addr, _, label = line.partition("#")
            out.append((addr.strip(), label.strip(), n))
    return out
