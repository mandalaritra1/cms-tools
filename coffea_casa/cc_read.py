#!/usr/bin/env python
"""Read files / list dirs on a coffea-casa single-user server via API token.

Companion to cc_exec.py. Uses the Jupyter Contents API (read-only here).
Auth: $CC_TOKEN. Run with any python that has `requests`.

Examples
--------
  CC_TOKEN=xxx <py> cc_read.py --ls new_git/TTbarHadronicSkimmer_coffea2025/outputs
  CC_TOKEN=xxx <py> cc_read.py --cat recomb_sig.log --tail 20
"""
import os, sys, argparse, requests

DEF_BASE = os.environ.get("CC_BASE", "https://coffea.casa/user/aritra.mandal@cern.ch")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEF_BASE)
    ap.add_argument("--ls", metavar="PATH", help="list a directory")
    ap.add_argument("--cat", metavar="PATH", help="print a text file")
    ap.add_argument("--tail", type=int, default=0, help="with --cat, show only last N lines")
    args = ap.parse_args()
    tok = os.environ.get("CC_TOKEN") or sys.exit("ERROR: set $CC_TOKEN")
    base = args.base.rstrip("/")
    hdr = {"Authorization": f"token {tok}"}

    if args.ls is not None:
        u = f"{base}/api/contents/{args.ls.strip('/')}?content=1&type=directory"
        d = requests.get(u, headers=hdr, timeout=60).json()
        print(f"# {d.get('path')}")
        for c in sorted(d.get("content", []), key=lambda x: x["name"]):
            kind = "d" if c["type"] == "directory" else "f"
            print(f"  {kind} {c.get('size') or 0:>12}  {c['name']}  ({c.get('last_modified','')[:19]})")
    if args.cat is not None:
        u = f"{base}/api/contents/{args.cat.strip('/')}?content=1&format=text&type=file"
        d = requests.get(u, headers=hdr, timeout=60).json()
        txt = d.get("content", "")
        if args.tail:
            txt = "\n".join(txt.splitlines()[-args.tail:])
        print(txt)


if __name__ == "__main__":
    main()
