"""Calculations on API responses: balances and per-tx movements."""

SATS = 100_000_000
MAX_SEEN = 1000


def fmt_btc(sats, sign=False):
    s = "%.8f" % (abs(sats) / SATS)
    if sign:
        return ("+" if sats >= 0 else "-") + s
    return ("-" if sats < 0 else "") + s


def summarize(data):
    """Summary of /address/<addr>: confirmed and mempool kept apart."""
    chain = data.get("chain_stats", {})
    mem = data.get("mempool_stats", {})
    c_in = chain.get("funded_txo_sum", 0)
    c_out = chain.get("spent_txo_sum", 0)
    m_in = mem.get("funded_txo_sum", 0)
    m_out = mem.get("spent_txo_sum", 0)
    return {
        "address": data.get("address"),
        "balance": c_in - c_out,
        "received": c_in,
        "sent": c_out,
        "tx_count": chain.get("tx_count", 0),
        "mempool_balance": m_in - m_out,
        "mempool_tx_count": mem.get("tx_count", 0),
    }


def tx_delta(tx, addr):
    """Satoshis going into (+) or out of (-) addr in this tx."""
    received = sum(o.get("value", 0) for o in tx.get("vout", [])
                   if o.get("scriptpubkey_address") == addr)
    spent = 0
    for i in tx.get("vin", []):
        prev = i.get("prevout") or {}
        if prev.get("scriptpubkey_address") == addr:
            spent += prev.get("value", 0)
    return received - spent


def tx_status(tx):
    st = tx.get("status") or {}
    if st.get("confirmed"):
        return "confirmed (block %s)" % st.get("block_height", "?")
    return "unconfirmed"


def diff_txs(txs, addr_state):
    """Compare the tx list with the saved state.

    Returns (events, new_state). An event is a dict with
    kind = "new" | "confirmed".
    """
    seen = dict(addr_state.get("txs", {}))  # txid -> confirmed (bool)
    events = []
    for tx in txs:
        txid = tx["txid"]
        confirmed = bool((tx.get("status") or {}).get("confirmed"))
        if txid not in seen:
            events.append({"kind": "new", "tx": tx})
        elif confirmed and not seen[txid]:
            events.append({"kind": "confirmed", "tx": tx})
        seen[txid] = confirmed
    # keep the state bounded: txs on this page are always kept,
    # plus the most recently seen ones up to MAX_SEEN
    if len(seen) > MAX_SEEN:
        page = {t["txid"] for t in txs}
        others = [k for k in seen if k not in page]
        drop = set(others[:len(seen) - MAX_SEEN])
        seen = {k: v for k, v in seen.items() if k not in drop}
    # oldest first, reads better in a log
    events.reverse()
    return events, {"txs": seen}
