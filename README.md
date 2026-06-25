# cms-tools

Small, reusable tools for CMS analysis work — the kind of thing you write once
to solve a real annoyance and then want in every project. Each tool lives in its
own self-contained directory so this repo can be dropped into any analysis as a
**git submodule** without dragging in unrelated dependencies.

> Designed to grow: every time a one-off helper turns out to be reusable, it
> gets cleaned up and added here as a new feature directory.

## Features

| feature | what it does |
|---------|--------------|
| [`coffea_casa/`](coffea_casa/) | Drive [coffea-casa](https://coffea.casa) from a plain terminal via a JupyterHub API token — read files (Contents API) and run code (kernel websocket), no SSH or browser. Launch long jobs that outlive the kernel. |
| [`viewhists/`](viewhists/) | Local Streamlit viewer for `.coffea`/`.pkl` files of `hist` objects — `viewhists data*.coffea` to slice/integrate axes down to 1-D/2-D, overlay files, and view their sum. Memory-conscious for large files. |

## Use as a submodule

From the analysis repo you want to use these tools in:

```bash
git submodule add git@github.com:mandalaritra1/cms-tools.git tools
git submodule update --init --recursive
```

Then run a tool directly, e.g.:

```bash
export CC_TOKEN=...        # see coffea_casa/README.md
python tools/coffea_casa/cc_read.py --ls some/output/dir
```

To pull later updates: `git submodule update --remote tools`.

## Conventions

- **No secrets in the repo.** Tools read credentials from environment variables
  (`CC_TOKEN`, etc.), never from committed files. `.gitignore` blocks the
  common secret-file patterns; keep it that way.
- **Self-contained features.** Each top-level directory is one feature with its
  own `README.md` and (if needed) `requirements.txt`. A feature should not
  import from a sibling feature.
- **Runnable, not necessarily installed.** Tools are plain scripts you invoke
  with `python <feature>/<script>.py`; no global install required.

## Adding a feature

1. `mkdir my_feature/` with the script(s), a `README.md`, and a
   `requirements.txt` if it has deps.
2. Add a row to the **Features** table above.
3. Keep credentials in env vars; never commit a token.

## License

MIT — see [LICENSE](LICENSE).
