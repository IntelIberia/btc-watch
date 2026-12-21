"""Minimal client for the Esplora REST API (mempool.space, blockstream.info...)."""

import json
import ssl
import urllib.error
import urllib.request

from . import __version__

DEFAULT_API = "https://mempool.space/api"
USER_AGENT = "btc-watch/%s" % __version__


class ApiError(Exception):
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


def _ssl_context():
    # python.org builds on macOS don't use the system certificates;
    # use certifi when available. Verification is never disabled.
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class EsploraClient:
    def __init__(self, base=DEFAULT_API, timeout=20, user_agent=USER_AGENT):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.user_agent = user_agent
        self._ctx = _ssl_context() if self.base.startswith("https://") else None

    def _get(self, path):
        url = self.base + path
        req = urllib.request.Request(url, headers={
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self._ctx) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read()[:200].decode("utf-8", "replace").strip()
            raise ApiError("HTTP %d on %s: %s" % (e.code, path, body), e.code)
        except urllib.error.URLError as e:
            raise ApiError("could not connect to %s: %s" % (self.base, e.reason))
        except OSError as e:
            raise ApiError("could not read response from %s: %s" % (self.base, e))
        except ValueError:
            raise ApiError("response is not JSON on %s" % path)

    def address(self, addr):
        data = self._get("/address/%s" % addr)
        if not isinstance(data, dict):
            raise ApiError("address response must be a JSON object")
        for key in ("chain_stats", "mempool_stats"):
            stats = data.get(key, {})
            if not isinstance(stats, dict) or any(
                    type(stats.get(k, 0)) is not int or stats.get(k, 0) < 0
                    for k in ("funded_txo_sum", "spent_txo_sum", "tx_count")):
                raise ApiError("invalid %s in address response" % key)
        return data

    def txs(self, addr):
        """First page of txs: mempool ones plus the most recent confirmed."""
        data = self._get("/address/%s/txs" % addr)
        if not isinstance(data, list):
            raise ApiError("transaction response must be a JSON list")
        for tx in data:
            if (not isinstance(tx, dict) or not isinstance(tx.get("txid"), str)
                    or not isinstance(tx.get("status", {}), dict)):
                raise ApiError("invalid transaction in response")
            status = tx.get("status", {})
            if type(status.get("confirmed", False)) is not bool:
                raise ApiError("invalid transaction confirmation status")
            for key in ("vin", "vout"):
                items = tx.get(key, [])
                if not isinstance(items, list):
                    raise ApiError("invalid transaction %s" % key)
                for item in items:
                    if not isinstance(item, dict):
                        raise ApiError("invalid transaction %s entry" % key)
                    output = (item.get("prevout") or {}) if key == "vin" else item
                    if (not isinstance(output, dict) or type(output.get("value", 0)) is not int
                            or output.get("value", 0) < 0):
                        raise ApiError("invalid transaction output value")
        return data
