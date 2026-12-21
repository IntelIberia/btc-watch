"""Command line: check, info and watch."""

import argparse
import sys
import time
from datetime import datetime, timezone

from . import __version__, core, notify, state
from .address import AddressError, validate
from .api import DEFAULT_API, ApiError, EsploraClient

MIN_INTERVAL = 2
DEFAULT_STATE = "btc-watch-state.json"


def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def err(msg):
    print("btc-watch: " + msg, file=sys.stderr)


def collect_targets(args):
    """Merge addresses from the command line and the watchlist."""
    targets = []
    for a in args.addresses or []:
        targets.append((a, ""))
    if getattr(args, "watchlist", None):
        for addr, label, n in state.read_watchlist(args.watchlist):
            targets.append((addr, label))
    out, bad = [], 0
    seen = set()
    for addr, label in targets:
        try:
            norm = validate(addr)["address"]
        except AddressError as e:
            err("%s: %s" % (addr, e))
            bad += 1
            continue
        if norm not in seen:
            seen.add(norm)
            out.append((norm, label))
    return out, bad


def cmd_check(args):
    rc = 0
    for a in args.addresses:
        try:
            info = validate(a)
            print("OK     %-8s %-10s %s" % (info["network"], info["type"], info["address"]))
        except AddressError as e:
            print("BAD    %s  (%s)" % (a, e))
            rc = 1
    return rc


def cmd_info(args, client):
    targets, bad = collect_targets(args)
    rc = 1 if bad else 0
    for addr, label in targets:
        try:
            s = core.summarize(client.address(addr))
        except ApiError as e:
            err(str(e))
            rc = 1
            continue
        print(addr + ("  [%s]" % label if label else ""))
        print("  balance      %s BTC" % core.fmt_btc(s["balance"]))
        print("  received     %s BTC" % core.fmt_btc(s["received"]))
        print("  sent         %s BTC" % core.fmt_btc(s["sent"]))
        print("  txs          %d" % s["tx_count"])
        if s["mempool_tx_count"]:
            print("  mempool      %s BTC in %d unconfirmed tx"
                  % (core.fmt_btc(s["mempool_balance"], sign=True), s["mempool_tx_count"]))
        else:
            print("  mempool      nothing pending")
    return rc


def make_event(addr, label, ev):
    tx = ev["tx"]
    delta = core.tx_delta(tx, addr)
    st = tx.get("status") or {}
    return {
        "kind": ev["kind"],
        "address": addr,
        "label": label,
        "txid": tx["txid"],
        "direction": "in" if delta >= 0 else "out",
        "amount_sats": delta,
        "amount_btc": core.fmt_btc(delta, sign=True),
        "confirmed": bool(st.get("confirmed")),
        "block_height": st.get("block_height") or "",
        "detected_at": now_utc(),
    }


def format_event(e):
    name = e["label"] or e["address"]
    if e["kind"] == "confirmed":
        what = "CONFIRMED"
    else:
        what = "IN" if e["direction"] == "in" else "OUT"
    status = ("block %s" % e["block_height"]) if e["confirmed"] else "unconfirmed"
    return "%s  %s  %-9s %s BTC  %s  %s" % (
        e["detected_at"], name, what, e["amount_btc"], e["txid"], status)


def poll_once(client, targets, st, out=print, on_event=None, pause=1.0, on_error=None):
    """One pass over all addresses. Updates st in place, returns events."""
    events = []
    for i, (addr, label) in enumerate(targets):
        if i and pause:
            time.sleep(pause)  # be gentle with the API
        try:
            txs = client.txs(addr)
        except ApiError as e:
            err("%s: %s" % (addr, e))
            if on_error:
                on_error(e)
            if e.status == 429:
                time.sleep(30)
            continue
        prev = st["addresses"].get(addr)
        found, new_state = core.diff_txs(txs, prev or {})
        if label:
            new_state["label"] = label
        st["addresses"][addr] = new_state
        if prev is None:
            out("%s  %s  baseline: %d txs recorded, alerting on new ones from now on"
                % (now_utc(), label or addr, len(new_state["txs"])))
            continue
        # if no tx on the page was known before, there may be a gap
        if txs and prev.get("txs") and not any(t["txid"] in prev["txs"] for t in txs):
            err("%s: every tx on the page is new, some may have been missed" % addr)
        for f in found:
            e = make_event(addr, label, f)
            events.append(e)
            out(format_event(e))
            if on_event:
                on_event(e)
    return events


def cmd_watch(args, client):
    if args.interval < MIN_INTERVAL:
        err("minimum interval is %d minutes" % MIN_INTERVAL)
        return 2
    targets, bad = collect_targets(args)
    if not targets:
        err("no addresses to watch")
        return 2

    def on_event(e):
        if args.exec_cmd:
            problem = notify.run_command(args.exec_cmd, e)
            if problem:
                err("command: " + problem)
        if args.webhook:
            problem = notify.post_webhook(args.webhook, e)
            if problem:
                err("webhook: " + problem)

    st = state.load(args.state)
    failed = False

    def on_error(error):
        nonlocal failed
        failed = True

    print("%s  watching %d address(es) every %d min via %s"
          % (now_utc(), len(targets), args.interval, client.base), flush=True)
    try:
        while True:
            failed = False
            poll_once(client, targets, st,
                      out=lambda s: print(s, flush=True), on_event=on_event,
                      on_error=on_error)
            state.save(args.state, st)
            if args.once:
                break
            time.sleep(args.interval * 60)
    except KeyboardInterrupt:
        state.save(args.state, st)
        print()
    return 1 if bad or failed else 0


def build_parser():
    p = argparse.ArgumentParser(
        prog="btc-watch",
        description="Look up and watch public Bitcoin addresses through an Esplora API.")
    p.add_argument("--api", default=DEFAULT_API,
                   help="API base URL (default: %(default)s)")
    p.add_argument("--version", action="version", version="btc-watch " + __version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="validate addresses offline")
    c.add_argument("addresses", nargs="+")

    i = sub.add_parser("info", help="balance, received, sent and tx count")
    i.add_argument("addresses", nargs="*")
    i.add_argument("-w", "--watchlist", help="file with one address per line")

    w = sub.add_parser("watch", help="alert when new txs show up")
    w.add_argument("addresses", nargs="*")
    w.add_argument("-w", "--watchlist", help="file with one address per line")
    w.add_argument("-i", "--interval", type=int, default=10,
                   help="minutes between polls (minimum 2, default 10)")
    w.add_argument("--state", default=DEFAULT_STATE,
                   help="state file (default: ./%(default)s)")
    w.add_argument("--exec", dest="exec_cmd", metavar="CMD",
                   help="command to run for each alert (gets BTCW_* env vars)")
    w.add_argument("--webhook", metavar="URL", help="POST each alert as JSON")
    w.add_argument("--once", action="store_true", help="single pass, then exit")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd in ("info", "watch") and not (args.addresses or args.watchlist):
        err("give at least one address or a --watchlist")
        return 2
    try:
        client = EsploraClient(args.api)
        if args.cmd == "info":
            return cmd_info(args, client)
        return cmd_watch(args, client)
    except (OSError, ValueError) as e:
        err(str(e))
        return 2


if __name__ == "__main__":
    sys.exit(main())
