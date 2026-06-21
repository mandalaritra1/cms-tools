#!/usr/bin/env python
"""Run code on a coffea-casa (JupyterHub) single-user server via an API token.

Auth: JupyterHub API token in $CC_TOKEN (mint at coffea.casa Hub -> Token).
It authenticates to BOTH the Hub and the user's single-user server, so we can
create a kernel and drive it over its websocket — no SSH, no browser.

Run with the websocket-client-capable python:
  /Users/aritra/Projects/TTbarHadronicSkimmer/coffea-dask/bin/python

Examples
--------
  CC_TOKEN=xxx <py> cc_exec.py --code "import socket; print(socket.gethostname())"
  CC_TOKEN=xxx <py> cc_exec.py --file local_snippet.py
  # launch a long job that SURVIVES kernel deletion (setsid fully detaches):
  CC_TOKEN=xxx <py> cc_exec.py --code "import subprocess as s; s.run('setsid bash -c \\'cd ~/dir && python job.py > ~/job.log 2>&1\\' </dev/null &', shell=True)"
  # then monitor with cc_read.py (Contents API) — the kernel can be gone.

Notes
-----
- Default DELETES the kernel afterwards (stateless). Use --keep to reuse it
  (pass --kernel <id> on a later call to attach to the same one).
- `!shell` and subprocess work inside the python3 kernel. For detached long
  jobs use `setsid ... </dev/null &` so they outlive the kernel.
"""
import os, sys, json, uuid, time, argparse
from datetime import datetime, timezone
import requests, websocket

DEF_BASE = os.environ.get("CC_BASE", "https://coffea.casa/user/aritra.mandal@cern.ch")


def _hdr(tok):
    return {"Authorization": f"token {tok}"}


def _make_exec(code, session):
    msg_id = uuid.uuid4().hex
    msg = {
        "header": {"msg_id": msg_id, "username": "claude", "session": session,
                   "msg_type": "execute_request", "version": "5.3",
                   "date": datetime.now(timezone.utc).isoformat()},
        "parent_header": {}, "metadata": {},
        "content": {"code": code, "silent": False, "store_history": False,
                    "user_expressions": {}, "allow_stdin": False,
                    "stop_on_error": True},
        "channel": "shell", "buffers": [],
    }
    return msg_id, msg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEF_BASE)
    ap.add_argument("--code")
    ap.add_argument("--file")
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--keep", action="store_true", help="don't delete the kernel after")
    ap.add_argument("--kernel", help="attach to an existing kernel id instead of creating one")
    args = ap.parse_args()

    tok = os.environ.get("CC_TOKEN")
    if not tok:
        sys.exit("ERROR: set $CC_TOKEN")
    code = open(args.file).read() if args.file else args.code
    if not code:
        sys.exit("ERROR: need --code or --file")

    base = args.base.rstrip("/")
    created = False
    if args.kernel:
        kid = args.kernel
    else:
        r = requests.post(f"{base}/api/kernels", headers=_hdr(tok),
                          json={"name": "python3"}, timeout=60)
        r.raise_for_status()
        kid = r.json()["id"]
        created = True
        print(f"[cc_exec] kernel {kid}", file=sys.stderr)

    session = uuid.uuid4().hex
    wsbase = base.replace("https://", "wss://").replace("http://", "ws://")
    wsurl = f"{wsbase}/api/kernels/{kid}/channels?session_id={session}"
    rc = 0
    try:
        ws = websocket.create_connection(wsurl, header=[f"Authorization: token {tok}"],
                                         timeout=args.timeout)
        msg_id, msg = _make_exec(code, session)
        ws.send(json.dumps(msg))
        deadline = time.time() + args.timeout
        got_idle = got_reply = False
        ws.settimeout(5)
        while time.time() < deadline and not (got_idle and got_reply):
            try:
                raw = ws.recv()
            except websocket.WebSocketTimeoutException:
                continue
            if not raw:
                continue
            m = json.loads(raw)
            if m.get("parent_header", {}).get("msg_id") != msg_id:
                continue  # skip kernel-startup / unrelated traffic
            mt = m.get("header", {}).get("msg_type")
            c = m.get("content", {})
            if mt == "stream":
                (sys.stdout if c.get("name") == "stdout" else sys.stderr).write(c.get("text", ""))
            elif mt in ("execute_result", "display_data"):
                txt = c.get("data", {}).get("text/plain")
                if txt is not None:
                    print(txt)
            elif mt == "error":
                sys.stderr.write("\n".join(c.get("traceback", [])) + "\n")
                rc = 1
            elif mt == "status" and c.get("execution_state") == "idle":
                got_idle = True
            elif mt == "execute_reply":
                got_reply = True
                if c.get("status") == "error":
                    rc = 1
        ws.close()
        if not (got_idle and got_reply):
            sys.stderr.write("[cc_exec] WARNING: timed out before completion\n")
            rc = rc or 2
    finally:
        if created and not args.keep:
            try:
                requests.delete(f"{base}/api/kernels/{kid}", headers=_hdr(tok), timeout=30)
            except Exception as e:
                sys.stderr.write(f"[cc_exec] kernel delete failed: {e}\n")
    sys.exit(rc)


if __name__ == "__main__":
    main()
