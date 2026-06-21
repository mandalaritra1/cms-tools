# coffea-casa remote control (token + Jupyter API)

Drive [coffea-casa](https://coffea.casa) from a normal terminal — no SSH, no
browser — using a **JupyterHub API token**. coffea-casa is a JupyterHub; a Hub
token authenticates to both the Hub and your single-user server, so we can read
files and run code over the Jupyter REST + kernel-websocket APIs.

## Install deps

```bash
pip install -r requirements.txt        # requests + websocket-client
```

Any Python with `requests` (for `cc_read.py`) and `websocket-client` (for
`cc_exec.py`) works. If you already have a coffea/dask environment, that
interpreter almost certainly has both.

## Setup

1. Mint a token: coffea.casa → top-right → **Token** → *Request new API token*
   (set a sensible expiry). Copy it.
2. Export it (do **not** commit it anywhere):
   ```bash
   export CC_TOKEN=<the-token>
   # optional — defaults to your single-user server:
   export CC_BASE=https://coffea.casa/user/<your-cern-id>@cern.ch
   ```

## Read (monitor) — `cc_read.py`

Read-only access to the Contents API: list directories, cat/tail logs & outputs.

```bash
CC_TOKEN=$CC_TOKEN python cc_read.py --ls outputs/ntuples_sig
CC_TOKEN=$CC_TOKEN python cc_read.py --cat run.log --tail 20
```

## Execute — `cc_exec.py`

Run code on a freshly created kernel, capture stdout/stderr/results, then delete
the kernel (stateless by default).

```bash
CC_TOKEN=$CC_TOKEN python cc_exec.py --code "import socket; print(socket.gethostname())"
CC_TOKEN=$CC_TOKEN python cc_exec.py --file local_snippet.py   # run a local .py on the server
```

`--keep` keeps the kernel alive; `--kernel <id>` attaches to an existing one.

## Launch a long job (survives kernel deletion)

The kernel dies after `cc_exec` returns, so **detach** the work with `setsid`
and monitor the log via `cc_read`:

```bash
cat > /tmp/launch.py <<'PY'
import subprocess
subprocess.run(
  "setsid bash -lc 'cd ~/my_analysis && "
  "python long_job.py > ~/job.log 2>&1' </dev/null &",
  shell=True)
print("launched")
PY
CC_TOKEN=$CC_TOKEN python cc_exec.py --file /tmp/launch.py
# then poll (the kernel can be gone — the job keeps running):
CC_TOKEN=$CC_TOKEN python cc_read.py --cat job.log --tail 30
```

## How it works

- **Hub API** `GET https://coffea.casa/hub/api/user` validates the token.
- **Contents API** `GET .../user/<user>/api/contents/<path>?content=1` lists a
  dir or reads a file (text via `&format=text`).
- **Kernel execute**: `POST .../api/kernels` creates a kernel; its websocket
  `wss://.../api/kernels/<id>/channels` takes Jupyter `execute_request`
  messages. We collect `stream`/`execute_result`/`error` from iopub until the
  `idle` status + the `execute_reply` for our `msg_id`. Token auth skips XSRF,
  so there's no cookie/`_xsrf` dance.

## Notes / caveats

- The token = acting as you. Keep it secret; it's short-lived by design. A `401`
  means it expired — mint a new one.
- coffea-casa's Dask is much better-resourced than a typical interactive cluster
  — prefer it for big skims / ntuple production; keep heavy single-node work
  (e.g. Combine fits) wherever that lives.
- This is read + execute over HTTPS/WSS only.
