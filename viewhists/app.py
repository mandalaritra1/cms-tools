"""viewhists — a tiny local Streamlit viewer for coffea/pkl files of hist objects.

Launch via the `viewhists` wrapper (which resolves your globs and starts
streamlit), or directly:

    streamlit run app.py -- file1.coffea file2.coffea

Pick a histogram, slice/integrate its categorical & continuous axes down to 1-D
(or 2-D), overlay several files and/or view their sum. Built to stay light on
memory: full files are loaded transiently and only the selected histograms are
cached (see vhcore for the rationale).
"""
import io
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vhcore  # noqa: E402

STARS_PATH = os.path.expanduser("~/.config/viewhists/stars.json")

# Plot styling knobs.
COM_ENERGY = 13.6            # Run 3 centre-of-mass energy -> "(13.6 TeV)" rlabel
CMS_LABEL_FONTSIZE = 20      # hep.cms.label base size
LEGEND_FONTSIZE = 14         # legend text size
DARK_BG = "#0e1117"          # matches Streamlit's dark theme
DARK_FG = "#d7dae0"


def file_label(path):
    """Basename without the histogram-file extension (for legends)."""
    b = os.path.basename(path)
    for ext in (".pkl.gz", ".coffea", ".pickle", ".pkl"):
        if b.endswith(ext):
            return b[: -len(ext)]
    return b


def auto_group(label):
    """Default sample name for a file: its first underscore-token.

    e.g. ``data_2024_C`` -> ``data``, ``TTbar_2025_inclusive`` -> ``TTbar``.
    """
    return label.split("_")[0] if label else label

st.set_page_config(page_title="viewhists", layout="wide")


# --------------------------------------------------------------------------- #
# Cached loaders — memory-bounded (see vhcore docstring)
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False, max_entries=256)
def manifest_of(path, mtime):
    """Tiny per-file structure summary. Cheap to keep around forever."""
    return vhcore.manifest(path)


@st.cache_resource(max_entries=32)
def one_hist(path, mtime, key):
    """One histogram from one file. cache_resource = no extra pickle copy.

    Treat the result as read-only; reductions return fresh objects.
    """
    return vhcore.load_one_hist(path, key)


def summed(paths, mtimes, key):
    items = [one_hist(p, m, key) for p, m in zip(paths, mtimes)]
    return vhcore.sum_hists(items)


def mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


# --------------------------------------------------------------------------- #
# Starred-file persistence
# --------------------------------------------------------------------------- #
def load_stars():
    try:
        with open(STARS_PATH) as f:
            return [p for p in json.load(f) if os.path.exists(p)]
    except (OSError, ValueError):
        return []


def save_stars(paths):
    os.makedirs(os.path.dirname(STARS_PATH), exist_ok=True)
    with open(STARS_PATH, "w") as f:
        json.dump(sorted(set(paths)), f, indent=2)


def scan_folder(folder):
    folder = os.path.expanduser(folder)
    if not os.path.isdir(folder):
        return []
    out = []
    for name in os.listdir(folder):
        if name.endswith(vhcore.HIST_EXTS):
            out.append(os.path.join(folder, name))
    return sorted(out)


# --------------------------------------------------------------------------- #
# Sidebar — choose files
# --------------------------------------------------------------------------- #
ARGV_FILES = [os.path.abspath(p) for p in sys.argv[1:] if os.path.exists(p)]
START_DIR = os.environ.get("VIEWHISTS_CWD") or (
    os.path.dirname(ARGV_FILES[0]) if ARGV_FILES else os.getcwd()
)

st.sidebar.title("📊 viewhists")
source = st.sidebar.radio(
    "File source",
    ["Command-line files", "Scan a folder", "Starred ★"],
    index=0 if ARGV_FILES else 1,
)

if source == "Command-line files":
    candidates = ARGV_FILES
    if not candidates:
        st.sidebar.info("No files passed. Try: `viewhists data*.coffea`")
elif source == "Scan a folder":
    folder = st.sidebar.text_input("Folder", value=START_DIR)
    candidates = scan_folder(folder)
    st.sidebar.caption(f"{len(candidates)} file(s) in folder")
else:
    candidates = load_stars()
    if not candidates:
        st.sidebar.info("No starred files yet — add some below.")

selected = st.sidebar.multiselect(
    "Files to plot / sum",
    options=candidates,
    default=candidates,
    format_func=os.path.basename,
)

# Manage the persistent starred set.
known = sorted(set(candidates) | set(load_stars()) | set(ARGV_FILES))
with st.sidebar.expander("★ Manage starred files"):
    stars = st.multiselect(
        "Starred (saved across sessions)",
        options=known,
        default=load_stars(),
        format_func=os.path.basename,
    )
    if st.button("Save starred set"):
        save_stars(stars)
        st.success(f"Saved {len(stars)} starred file(s).")

if selected:
    total = sum(os.path.getsize(p) for p in selected if os.path.exists(p))
    st.sidebar.caption(f"{len(selected)} selected · {total/1e6:.1f} MB on disk")

if not selected:
    st.title("viewhists")
    st.info("Select one or more files in the sidebar to begin.")
    st.stop()


# --------------------------------------------------------------------------- #
# Histogram + axis selection
# --------------------------------------------------------------------------- #
mtimes = [mtime(p) for p in selected]
manifests = [manifest_of(p, m) for p, m in zip(selected, mtimes)]

# Hist keys common to ALL selected files (so summing is always valid).
hist_key_sets = [
    {k for k, v in man.items() if v["kind"] == "hist"} for man in manifests
]
common = sorted(set.intersection(*hist_key_sets)) if hist_key_sets else []
if not common:
    st.error("The selected files share no common histogram keys.")
    st.stop()

dropped = set.union(*hist_key_sets) - set(common)

c1, c2 = st.columns([2, 3])
with c1:
    key = st.selectbox("Histogram", common, help="Keys present in every selected file")
if dropped:
    c2.caption(f"{len(dropped)} key(s) not common to all files were hidden.")

# Merge axis info across selected files so categorical dropdowns show the *union*
# of categories (e.g. data may only have systematic=nominal while MC has many).
axes = [dict(a) for a in manifests[0][key]["axes"]]
for i, a in enumerate(axes):
    if a["categorical"]:
        cats = list(a["categories"])
        seen = set(cats)
        for man in manifests[1:]:
            for c in man[key]["axes"][i]["categories"]:
                if c not in seen:
                    seen.add(c)
                    cats.append(c)
        a["categories"] = cats
ax_names = [a["name"] or f"axis{i}" for i, a in enumerate(axes)]
cont = [a for a in axes if not a["categorical"]]

st.markdown(f"**`{key}`** — {len(axes)}D · axes: " +
            ", ".join(f"`{a['name']}`({a['type']})" for a in axes))

plot_type = "1D"
if len(cont) >= 2:
    plot_type = st.radio("Plot type", ["1D", "2D"], horizontal=True)

# Choose the axis/axes to keep on display.
default_x = cont[-1]["name"] if cont else ax_names[-1]
colx, coly = st.columns(2)
x_axis = colx.selectbox("X axis", ax_names, index=ax_names.index(default_x))
keep_names = [x_axis]
if plot_type == "2D":
    y_opts = [n for n in ax_names if n != x_axis]
    default_y = next((a["name"] for a in cont if a["name"] != x_axis), y_opts[0])
    y_axis = coly.selectbox("Y axis", y_opts, index=y_opts.index(default_y))
    keep_names.append(y_axis)

# Preserve original axis order for the kept axes.
keep = [n for n in ax_names if n in keep_names]

# Build reductions for every other axis.
reductions = {}
with st.expander("Axis selections (slice / integrate the other axes)", expanded=True):
    for a in axes:
        name = a["name"]
        if name in keep:
            continue
        if a["categorical"]:
            opts = ["∑ all"] + a["categories"]
            # Default to "nominal" where it exists (systematic axes) so data/MC
            # plots aren't summed over up/down variations; ∑ all elsewhere.
            default_idx = opts.index("nominal") if "nominal" in a["categories"] else 0
            choice = st.selectbox(f"`{name}`", opts, index=default_idx,
                                  key=f"red::{key}::{name}")
            if choice == "∑ all":
                reductions[name] = ("sum",)
            else:
                reductions[name] = ("cat", choice)  # resolved by value per-file
        else:
            lo, hi = a["lo"], a["hi"]
            rng = st.slider(
                f"`{name}` window (integrated)",
                min_value=float(lo), max_value=float(hi),
                value=(float(lo), float(hi)), key=f"rng::{key}::{name}",
            )
            if rng[0] <= lo and rng[1] >= hi:
                reductions[name] = ("sum",)
            else:
                reductions[name] = ("range", rng[0], rng[1])


# --------------------------------------------------------------------------- #
# Display options
# --------------------------------------------------------------------------- #
opt = st.columns(7)
overlay = opt[0].checkbox("Overlay files", value=True)
show_sum = opt[1].checkbox("Show sum", value=len(selected) > 1)
logy = opt[2].checkbox("log y", value=False)
density = opt[3].checkbox("Density", value=False)
errors = opt[4].checkbox("Stat. errors", value=True)
cms = opt[5].checkbox("CMS style", value=True)
dark = opt[6].checkbox("Dark mode", value=True)
rebin = st.slider("Rebin factor", 1, 10, 1) if plot_type == "1D" else 1

# --- Sample grouping: sum files within a group, overlay one curve per group ---
# e.g. all `data_*` -> one summed "data" curve, `TTbar_*` kept as its own curve.
group_mode = st.checkbox(
    "Group files into samples (sum within each group, overlay the groups)",
    help="Edit the auto-assigned group names below; files sharing a name are summed.",
)
groups = None
if group_mode:
    import pandas as pd
    df = pd.DataFrame({
        "file": [os.path.basename(p) for p in selected],
        "group": [auto_group(file_label(p)) for p in selected],
    })
    ed = st.data_editor(
        df, hide_index=True,
        key="groups::" + "|".join(sorted(os.path.basename(p) for p in selected)),
        column_config={
            "file": st.column_config.TextColumn("file", disabled=True),
            "group": st.column_config.TextColumn("sample group (editable)"),
        },
    )
    groups = {}
    for p, g in zip(selected, ed["group"].tolist()):
        groups.setdefault((str(g).strip() or "ungrouped"), []).append(p)
    st.caption("Groups → " + " · ".join(
        f"**{g}** ({len(ps)} file{'s' if len(ps) > 1 else ''})" for g, ps in groups.items()))


def apply_rebin(h1, n):
    if n <= 1:
        return h1
    import hist
    try:
        return h1[{h1.axes[0].name: hist.rebin(n)}]
    except Exception:
        st.warning(f"Could not rebin by {n} (nbins={len(h1.axes[0])}); showing unbinned.")
        return h1


# --------------------------------------------------------------------------- #
# Plotting
# --------------------------------------------------------------------------- #
def style_dark(fig, ax):
    """Recolour a finished figure for dark mode (applied last, after labels)."""
    fig.patch.set_facecolor(DARK_BG)
    ax.set_facecolor(DARK_BG)
    for spine in ax.spines.values():
        spine.set_color(DARK_FG)
    ax.tick_params(colors=DARK_FG, which="both")
    ax.xaxis.label.set_color(DARK_FG)
    ax.yaxis.label.set_color(DARK_FG)
    ax.title.set_color(DARK_FG)
    for t in ax.texts:                      # incl. the CMS / energy labels
        t.set_color(DARK_FG)
    leg = ax.get_legend()
    if leg is not None:
        leg.get_frame().set_facecolor(DARK_BG)
        leg.get_frame().set_edgecolor(DARK_FG)
        for txt in leg.get_texts():
            txt.set_color(DARK_FG)
    for cax in fig.axes:                    # colourbar (2-D)
        if cax is ax:
            continue
        cax.tick_params(colors=DARK_FG, which="both")
        cax.yaxis.label.set_color(DARK_FG)
        for spine in cax.spines.values():
            spine.set_color(DARK_FG)


def cms_label(ax):
    import mplhep as hep
    hep.cms.label("Preliminary", ax=ax, data=True,
                  com=COM_ENERGY, fontsize=CMS_LABEL_FONTSIZE)


def apply_modifiers(ax):
    """Apply the optional 'Plot modifiers' (x-limits + text annotation)."""
    if mod_xlim is not None:
        ax.set_xlim(*mod_xlim)
    if mod_text:
        ax.text(mod_text_x, mod_text_y, mod_text, transform=ax.transAxes,
                fontsize=mod_text_size, ha="left", va="top",
                color=(DARK_FG if dark else "black"))


def plot_1d(curves):
    import mplhep as hep
    if cms:
        plt.style.use(hep.style.CMS)
    fig, ax = plt.subplots(figsize=(9, 6))
    xlabel = next((a["label"] for a in axes if a["name"] == x_axis), x_axis)
    for label, h1 in curves:
        h1 = apply_rebin(h1, rebin)
        arr = vhcore.hist_to_arrays(h1)
        v, err = arr["values"], arr["err"]
        if arr["edges"] is not None:
            widths = np.diff(arr["edges"])
            if density and v.sum() > 0:
                norm = v.sum() * widths
                v = v / norm
                err = err / norm if err is not None else None
            hep.histplot(v, arr["edges"], yerr=(err if errors else None),
                         label=label, ax=ax)
        else:  # categorical x -> bars
            if density and v.sum() > 0:
                v = v / v.sum()
            ax.bar(arr["centers"], v, width=0.8, alpha=0.55, label=label)
            ax.set_xticks(arr["centers"])
            ax.set_xticklabels(arr["labels"], rotation=45, ha="right")
    if logy:
        ax.set_yscale("log")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("a.u. (density)" if density else "Events")
    ax.legend(fontsize=LEGEND_FONTSIZE)
    if cms:
        cms_label(ax)
    apply_modifiers(ax)
    if dark:
        style_dark(fig, ax)
    fig.tight_layout()
    return fig


def plot_2d(h2, title):
    import mplhep as hep
    if cms:
        plt.style.use(hep.style.CMS)
    fig, ax = plt.subplots(figsize=(8, 7))
    from matplotlib.colors import LogNorm
    norm = LogNorm() if logy else None
    hep.hist2dplot(h2, ax=ax, norm=norm)
    if cms:
        cms_label(ax)
    else:
        ax.set_title(title)
    apply_modifiers(ax)
    if dark:
        style_dark(fig, ax)
    fig.tight_layout()
    return fig


# --------------------------------------------------------------------------- #
# Plot modifiers (optional, on demand)
# --------------------------------------------------------------------------- #
xax_info = next((a for a in axes if a["name"] == x_axis), None)
x_is_cont = xax_info is not None and not xax_info["categorical"]
mod_xlim = None
mod_text = ""
mod_text_x = mod_text_y = 0.0
mod_text_size = 16
with st.expander("Plot modifiers — x-range & annotation (optional)"):
    if x_is_cont:
        lo, hi = float(xax_info["lo"]), float(xax_info["hi"])
        if st.checkbox("Custom x-range"):
            cxa, cxb = st.columns(2)
            xmin = cxa.number_input("x min", value=lo)
            xmax = cxb.number_input("x max", value=hi)
            mod_xlim = (xmin, xmax)
    else:
        st.caption("x-range applies to continuous axes only.")
    mod_text = st.text_input(
        r"Annotation text — math works, e.g. `$p_T > 400$ GeV`", value="")
    if mod_text:
        ca, cb, cc = st.columns(3)
        mod_text_x = ca.slider("text x (relative)", 0.0, 1.0, 0.60)
        mod_text_y = cb.slider("text y (relative)", 0.0, 1.0, 0.85)
        mod_text_size = cc.slider("text size", 8, 36, 16)


# --------------------------------------------------------------------------- #
# Build curves / render
# --------------------------------------------------------------------------- #
st.subheader("Plot")


def reduced_for(paths, keep_axes):
    """Sum the given files for `key`, then reduce to the kept axes."""
    h = summed(paths, [mtime(p) for p in paths], key)
    return vhcore.reduce_hist(h, keep_axes, reductions)


try:
    if plot_type == "2D":
        if group_mode and groups:
            gsel = st.selectbox("Show 2-D for group", list(groups.keys()))
            paths = groups[gsel]
            st.pyplot(plot_2d(reduced_for(paths, keep), f"{key} — {gsel}"))
            st.caption(f"2-D view: **{gsel}** (sum of {len(paths)} file(s)).")
        else:
            st.pyplot(plot_2d(reduced_for(selected, keep),
                              f"{key} — sum of {len(selected)} file(s)"))
            st.caption("2-D view shows the **sum** of the selected files.")
        fig_for_dl = None
    else:
        curves, skipped = [], []

        def add_curve(label, paths):
            try:
                curves.append((label, reduced_for(paths, keep)))
            except Exception as e:  # e.g. category missing in these files
                skipped.append((label, str(e)))

        if group_mode and groups:
            for gname, gpaths in groups.items():
                add_curve(gname, gpaths)
            if show_sum:
                add_curve(f"Σ all ({len(selected)})", selected)
        else:
            if overlay:
                for p in selected:
                    add_curve(file_label(p), [p])
            if show_sum and len(selected) >= 1:
                add_curve(f"Σ sum ({len(selected)})", selected)

        for label, msg in skipped:
            st.warning(f"Skipped **{label}** — {msg}")
        if not curves:
            st.warning("Nothing to draw — enable overlay/sum, or define a group.")
            st.stop()
        fig = plot_1d(curves)
        st.pyplot(fig)
        fig_for_dl = fig
except Exception as e:
    st.exception(e)
    st.stop()


# --------------------------------------------------------------------------- #
# Integrals + downloads
# --------------------------------------------------------------------------- #
if plot_type == "1D":
    st.subheader("Integrals")
    rows = []
    for label, h1 in curves:
        rows.append({"curve": label, "integral": vhcore.integral(h1)})
    st.dataframe(rows, hide_index=True)

    dcol = st.columns(2)
    if fig_for_dl is not None:
        buf = io.BytesIO()
        fig_for_dl.savefig(buf, format="png", dpi=150, bbox_inches="tight")
        dcol[0].download_button("⬇ PNG", buf.getvalue(),
                                file_name=f"{key}_{x_axis}.png", mime="image/png")

    # CSV of the displayed curves (aligned on the x-axis bins).
    base = vhcore.hist_to_arrays(apply_rebin(curves[0][1], rebin))
    lines = []
    if base["edges"] is not None:
        header = ["bin_lo", "bin_hi", "center"]
    else:
        header = ["category"]
    for label, _ in curves:
        header += [f"{label}", f"{label}_err"]
    lines.append(",".join(header))
    n = len(base["values"])
    cols = []
    for _, h1 in curves:
        a = vhcore.hist_to_arrays(apply_rebin(h1, rebin))
        cols.append((a["values"], a["err"]))
    for i in range(n):
        if base["edges"] is not None:
            row = [f"{base['edges'][i]:.6g}", f"{base['edges'][i+1]:.6g}",
                   f"{base['centers'][i]:.6g}"]
        else:
            row = [base["labels"][i]]
        for v, err in cols:
            row.append(f"{v[i]:.8g}")
            row.append(f"{(err[i] if err is not None else float('nan')):.8g}")
        lines.append(",".join(row))
    dcol[1].download_button("⬇ CSV (bin contents)", "\n".join(lines),
                            file_name=f"{key}_{x_axis}.csv", mime="text/csv")


# --------------------------------------------------------------------------- #
# Non-histogram contents (cutflows, metadata, …)
# --------------------------------------------------------------------------- #
others = {k: v for k, v in manifests[0].items() if v["kind"] == "other"}
if others:
    with st.expander(f"Non-histogram keys in {os.path.basename(selected[0])} "
                     f"({len(others)})"):
        for k, v in others.items():
            st.markdown(f"**`{k}`** · _{v['type']}_")
            st.code(v["preview"], language="python")
