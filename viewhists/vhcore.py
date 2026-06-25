"""Memory-conscious data layer for viewhists.

Loads coffea/pkl files that contain a dict of ``hist.Hist`` objects, summarises
their structure cheaply, and reduces/sums them for plotting. Pure compute — no
streamlit, no matplotlib — so it can be unit-tested headless and reused.

Memory strategy: a coffea ``.coffea`` file is a *single* lz4+pickle blob, so any
read deserialises the whole dict transiently. We never *retain* that dict:
loaders pull out just the one histogram the caller asked for and let the rest be
garbage-collected. Summing across files accumulates one file at a time, so peak
resident memory is ~one file plus the running total — not N files at once.
"""
from __future__ import annotations

import gzip
import pickle
from typing import Any

import numpy as np

# hist is only needed for isinstance checks / hist.loc; imported lazily-friendly.
import hist

LZ4_MAGIC = b"\x04\x22\x4d\x18"
GZIP_MAGIC = b"\x1f\x8b"
HIST_EXTS = (".coffea", ".pkl", ".pickle", ".pkl.gz")


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
def _unpickle(fobj):
    """Unpickle a stream, preferring cloudpickle (coffea writes with it)."""
    try:
        import cloudpickle
        return cloudpickle.load(fobj)
    except ModuleNotFoundError:
        return pickle.load(fobj)


def read_file(path: str) -> dict:
    """Load a coffea/pkl file into its top-level object (usually a dict).

    Auto-detects lz4 (coffea ``util.save``), gzip, and plain pickle by magic
    bytes — no dependency on coffea internals.
    """
    with open(path, "rb") as f:
        head = f.read(4)
    if head[:4] == LZ4_MAGIC:
        import lz4.frame
        with lz4.frame.open(path, "rb") as f:
            return _unpickle(f)
    if head[:2] == GZIP_MAGIC:
        with gzip.open(path, "rb") as f:
            return _unpickle(f)
    with open(path, "rb") as f:
        return _unpickle(f)


def load_one_hist(path: str, key: str) -> "hist.Hist":
    """Load a file and return just one histogram; the rest is freed on return."""
    obj = read_file(path)
    if not isinstance(obj, dict):
        raise TypeError(f"{path}: top-level object is {type(obj).__name__}, not a dict")
    if key not in obj:
        raise KeyError(f"{path}: no key {key!r}")
    h = obj[key]
    if not isinstance(h, hist.Hist):
        raise TypeError(f"{path}[{key!r}] is {type(h).__name__}, not a hist.Hist")
    return h  # `obj` goes out of scope -> collectable


def sum_hists(items: list["hist.Hist"]) -> "hist.Hist":
    """Add a list of compatible histograms into a new one (input untouched)."""
    if not items:
        raise ValueError("nothing to sum")
    acc = items[0].copy()
    for h in items[1:]:
        try:
            acc += h
        except Exception as e:  # mismatched axes etc.
            raise ValueError(f"histograms are not addable: {e}") from e
    return acc


# --------------------------------------------------------------------------- #
# Summarising (cheap manifest, kept in cache instead of the full file)
# --------------------------------------------------------------------------- #
def is_categorical(ax) -> bool:
    return type(ax).__name__ in ("StrCategory", "IntCategory")


def axis_info(ax) -> dict:
    name = getattr(ax, "name", "") or ""
    out = {
        "name": name,
        "type": type(ax).__name__,
        "nbins": len(ax),
        "categorical": is_categorical(ax),
        "label": getattr(ax, "label", "") or name,
    }
    if out["categorical"]:
        out["categories"] = [str(c) for c in ax]
    else:
        edges = np.asarray(ax.edges, dtype=float)
        out["lo"], out["hi"] = float(edges[0]), float(edges[-1])
    return out


def summarize(obj: dict) -> dict:
    """Tiny, picklable description of a file: per key its kind and (for hists)
    its axes. Cache *this*, never the full file."""
    out: dict[str, dict] = {}
    for k, v in obj.items():
        if isinstance(v, hist.Hist):
            out[k] = {
                "kind": "hist",
                "ndim": v.ndim,
                "axes": [axis_info(a) for a in v.axes],
            }
        else:
            try:
                rep = repr(v)
            except Exception:
                rep = f"<{type(v).__name__}>"
            out[k] = {
                "kind": "other",
                "type": type(v).__name__,
                "preview": rep[:400],
            }
    return out


def manifest(path: str) -> dict:
    return summarize(read_file(path))


# --------------------------------------------------------------------------- #
# Reduction / projection
# --------------------------------------------------------------------------- #
def reduce_hist(h: "hist.Hist", keep: list[str], reductions: dict[str, tuple]):
    """Reduce ``h`` down to the axes in ``keep`` (1 or 2 names).

    ``reductions`` maps every *other* axis name to a spec:
      ("sum",)              integrate the whole axis out
      ("cat", idx)          pick categorical bin at positional index ``idx``
      ("range", lo, hi)     integrate the continuous window [lo, hi)

    Categorical picks are resolved by *value* against this histogram's own axis,
    so heterogeneous files (e.g. data with only ``systematic=nominal`` vs. MC
    with many) each map the choice correctly — or raise KeyError if absent.
    """
    sel: dict[str, Any] = {}
    for name, spec in reductions.items():
        kind = spec[0]
        if kind == "sum":
            sel[name] = sum
        elif kind == "cat":
            cats = [str(c) for c in h.axes[name]]
            value = str(spec[1])
            if value not in cats:
                raise KeyError(f"category {value!r} not in axis {name!r} of this histogram")
            sel[name] = cats.index(value)
        elif kind == "range":
            sel[name] = slice(hist.loc(spec[1]), hist.loc(spec[2]), sum)
        else:
            raise ValueError(f"bad reduction spec {spec!r}")
    out = h[sel] if sel else h
    remaining = [a.name for a in out.axes]
    if remaining != keep:
        # `keep` axes should survive in original order; guard against bad input.
        raise ValueError(f"reduction left axes {remaining}, expected {keep}")
    return out


def hist_to_arrays(h1: "hist.Hist") -> dict:
    """Flatten a 1-D reduced hist into plot-ready arrays."""
    ax = h1.axes[0]
    vals = np.asarray(h1.values(), dtype=float)
    var = h1.variances()
    err = np.sqrt(np.asarray(var, dtype=float)) if var is not None else None
    if is_categorical(ax):
        return {
            "values": vals, "err": err, "edges": None,
            "centers": np.arange(len(ax), dtype=float),
            "labels": [str(c) for c in ax], "name": ax.name or "",
            "label": getattr(ax, "label", "") or ax.name or "",
        }
    edges = np.asarray(ax.edges, dtype=float)
    return {
        "values": vals, "err": err, "edges": edges,
        "centers": np.asarray(ax.centers, dtype=float),
        "labels": None, "name": ax.name or "",
        "label": getattr(ax, "label", "") or ax.name or "",
    }


def integral(h1: "hist.Hist") -> float:
    return float(np.asarray(h1.values(), dtype=float).sum())
