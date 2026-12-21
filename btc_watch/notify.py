"""Optional alerts: run a command or POST to a webhook."""

import json
import os
import shlex
import subprocess
import urllib.request

from .api import USER_AGENT, _ssl_context


def run_command(cmd, event, timeout=30):
    """Run cmd without a shell; event data goes in BTCW_* env vars."""
    env = dict(os.environ)
    for k, v in event.items():
        env["BTCW_" + k.upper()] = str(v)
    try:
        argv = shlex.split(cmd)
        if not argv:
            return "empty command"
        result = subprocess.run(argv, env=env, timeout=timeout, check=False)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        return str(e)
    if result.returncode:
        return "command exited with status %d" % result.returncode
    return None


def post_webhook(url, event, timeout=15):
    body = json.dumps(event).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=body, method="POST", headers={
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        })
        ctx = _ssl_context() if url.startswith("https://") else None
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            resp.read()
    except Exception as e:  # a failed alert must not kill the watch loop
        return str(e)
    return None
