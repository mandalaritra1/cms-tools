# viewhists — local histogram viewer for coffea/pkl files

A tiny [Streamlit](https://streamlit.io) app to **open a `.coffea`/`.pkl` file,
pick a `hist.Hist`, slice/integrate its axes down to 1-D (or 2-D), and plot it** —
overlaying several files and/or showing their **sum**. Inspired by
[sine-streamlit](https://github.com/mandalaritra1/sine-streamlit) but reworked to
be local-first and easy on memory for large files.

```bash
viewhists data*.coffea     # opens http://localhost:8501 ; Ctrl-C to close
```

## Quick start (one alias, auto-setup)

`viewhists-run.sh` bootstraps its **own** virtualenv the first time you run it
(installing streamlit, coffea, hist, mplhep, …), so the only setup you need is an
alias:

```bash
echo "alias viewhists='/path/to/cms-tools/viewhists/viewhists-run.sh'" >> ~/.zshrc
source ~/.zshrc

cd ~/Downloads
viewhists data*.coffea          # opens http://localhost:8501 ; Ctrl-C to close
```

The first launch builds a private venv at `~/.local/share/viewhists/` and installs
the dependencies (coffea is large — a minute or two, **once**); afterwards it opens
instantly. The env is rebuilt automatically if `requirements.txt` changes.

It prefers `python3.11` for the venv (coffea may not support the newest Python
yet); override with `VIEWHISTS_PYTHON=python3.x` or relocate the venv with
`VIEWHISTS_VENV=/some/path` if you like.

## Commands

```bash
viewhists data*.coffea          # explicit files (your shell expands the glob)
viewhists ~/Downloads/outputs/  # a folder -> every *.coffea / *.pkl inside
viewhists                       # *.coffea / *.pkl in the current directory
viewhists --starred             # the ★ set you saved from inside the app
```

## Run inside your own env (no auto-setup)

If you'd rather use an environment that already has `coffea` + `streamlit`:

```bash
pip install -r requirements.txt
python viewhists/viewhists data*.coffea          # the plain launcher
# or skip the launcher entirely:
streamlit run viewhists/app.py -- file1.coffea file2.coffea
```

## In the app

- **Sidebar** — choose the file source (command-line files, a folder scan, or
  your saved ★ starred set), then multiselect which files to plot/sum. The
  "Manage starred files" expander persists favourites to
  `~/.config/viewhists/stars.json`.
- **Histogram** — the dropdown lists keys present in *every* selected file (so a
  sum is always valid). Non-`hist` keys (cutflows, metadata, …) are previewed in
  an expander at the bottom.
- **Sample grouping** (checkbox) — for data-vs-MC style plots: assign each file a
  *group* name (auto-filled from the filename's first token, e.g. `data_*` →
  `data`, `TTbar_*` → `TTbar`) in a small editable table. Files sharing a group
  are **summed** into one curve; each group is overlaid separately. So you get
  all your data eras summed while every MC sample stays its own curve. Edit a row
  to split or merge groups however you like.
- **Axes** — pick the X axis (and Y for a 2-D view). Every *other* axis gets a
  control: categorical axes (e.g. `systematic`, `anacat`) get a selectbox with a
  `∑ all` option; continuous axes get a range slider that integrates the chosen
  window.
- **Display** — overlay each file and/or draw their sum, with log-y, density,
  stat-error bars, a CMS style toggle (`hep.cms.label`, 13.6 TeV), **dark mode**
  (on by default), and a rebin factor. Download the figure as PNG or the bin
  contents as CSV.
- **Plot modifiers** (an expander, optional) — set a custom x-range and drop a
  text annotation anywhere via relative x/y sliders. The annotation supports
  matplotlib math: just type e.g. `$p_T > 400$ GeV` directly in the box.

## Memory behaviour

A `.coffea` file is a single lz4+pickle blob, so any read deserialises the whole
dict — but viewhists never *keeps* it: loaders extract just the requested
histogram and let the rest be freed, and only those small histograms are cached
(`cache_resource`, bounded entries). **Summing across files accumulates one file
at a time**, so peak memory stays around one file plus the running total rather
than all files at once. See [`vhcore.py`](vhcore.py) for details.

## Files

| file | what it is |
|------|------------|
| [`viewhists-run.sh`](viewhists-run.sh) | self-bootstrapping wrapper — builds/refreshes the private venv, then launches (what the alias points at) |
| [`viewhists`](viewhists) | CLI launcher — resolves globs/folders/`--starred`, runs streamlit with the current Python |
| [`app.py`](app.py) | the Streamlit UI |
| [`vhcore.py`](vhcore.py) | pure data layer (load / summarise / reduce / sum) — no streamlit, unit-testable |
