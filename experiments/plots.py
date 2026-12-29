"""Figures, drawn only from results/*.json (never from in-memory numbers).

Colour: categorical slots 1-3 of a palette validated for colour-vision
deficiency (blue, orange, aqua; first three slots pass all-pairs), each also
given its own marker shape so identity never rests on colour alone.
Heatmaps use a single-hue sequential blue ramp, or a blue/red diverging ramp
with a grey midpoint when any value is negative.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402

INK = "#0b0b0b"
INK_2 = "#52514e"
GRID = "#d9d8d4"
SURFACE = "#fcfcfb"
NA_FILL = "#ecebe7"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]
MARKERS = ["o", "s", "^"]
SEQ = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
DIV_NEG = "#c43c3b"
DIV_MID = "#f0efec"

PDF_META = {"CreationDate": None, "Creator": None, "Producer": None}


def _style(ax) -> None:
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(INK_2)
        ax.spines[side].set_linewidth(0.8)
    ax.tick_params(colors=INK_2, labelsize=8, width=0.8)
    ax.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def _cmap(vmin: float, vmax: float):
    if vmin < 0:
        cmap = LinearSegmentedColormap.from_list("div", [DIV_NEG, DIV_MID, SEQ[-2]])
        lim = max(abs(vmin), abs(vmax), 1e-9)
        return cmap, TwoSlopeNorm(vmin=-lim, vcenter=0.0, vmax=lim)
    cmap = LinearSegmentedColormap.from_list("seq", ["#f4f8fd", *SEQ])
    return cmap, plt.Normalize(vmin=0.0, vmax=max(vmax, 1e-9))


def _luminance(rgba) -> float:
    def ch(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (ch(x) for x in rgba[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def exp_b_figures(json_path: Path, out_dir: Path, fmt: str = "pdf") -> list[Path]:
    res = json.loads(Path(json_path).read_text(encoding="utf-8"))
    cells = res["cells"]
    jobs = sorted({c["n_jobs"] for c in cells})
    conts = list(res["config"]["exp_b"]["contention"])
    slacks = list(res["config"]["exp_b"]["slack"])
    n_inst = max(c["n_instances"] for c in cells)
    cont_vals = res["config"]["exp_b"]["contention"]
    slack_vals = res["config"]["exp_b"]["slack"]

    def c_lab(k: str) -> str:
        return f"{k} ({cont_vals[k]:g})"

    def s_lab(k: str) -> str:
        return f"{k} ({slack_vals[k]:g})"

    out_dir.mkdir(parents=True, exist_ok=True)
    written = []

    # ---- gap heatmap: jobs x contention, one panel per slack ----------------
    vals = [c["gap_pct"]["mean"] for c in cells if c["gap_pct"]["mean"] is not None]
    vmin, vmax = (min(vals), max(vals)) if vals else (0.0, 1.0)
    cmap, norm = _cmap(vmin, vmax)
    fig, axes = plt.subplots(1, len(slacks), figsize=(3.3 * len(slacks), 0.95 * len(jobs) + 1.1), sharey=True)
    fig.patch.set_facecolor(SURFACE)
    for ax, s in zip(axes, slacks, strict=True):
        ax.set_facecolor(SURFACE)
        for yi, n in enumerate(jobs):
            for xi, c_label in enumerate(conts):
                cell = next(
                    c for c in cells if c["n_jobs"] == n and c["contention"] == c_label and c["slack"] == s
                )
                g = cell["gap_pct"]
                rect = dict(xy=(xi - 0.5, yi - 0.5), width=1, height=1, linewidth=2, edgecolor=SURFACE)
                if g["mean"] is None:
                    ax.add_patch(plt.Rectangle(facecolor=NA_FILL, hatch="///", **rect))
                    k = cell["n_instances"]
                    g_inc = cell["methods"]["greedy"]["instances_with_unscheduled"]
                    txt = "\n".join(
                        [
                            "no paired result",
                            "greedy incomplete",
                            f"{g_inc} of {k}",
                            "proven infeasible",
                            f"{cell['proven_infeasible']} of {k}",
                        ]
                    )
                    ax.text(xi, yi, txt, ha="center", va="center", fontsize=6, color=INK_2)
                    continue
                color = cmap(norm(g["mean"]))
                ax.add_patch(plt.Rectangle(facecolor=color, **rect))
                ink = "white" if _luminance(color) < 0.35 else INK
                mark = "*" if cell["crossover"] else ""
                # Two decimals below 0.1 so a tiny-but-positive CI is not printed as 0.0.
                nd = 2 if g["hi"] is not None and g["hi"] < 0.1 else 1
                ci = f"[{g['lo']:.{nd}f}, {g['hi']:.{nd}f}]" if g["lo"] is not None else "[n<2]"
                ax.text(
                    xi,
                    yi + 0.17,
                    f"{g['mean']:.{nd}f}%{mark}",
                    ha="center",
                    va="center",
                    fontsize=8.5,
                    color=ink,
                    fontweight="bold" if mark else "normal",
                )
                ax.text(xi, yi - 0.12, ci, ha="center", va="center", fontsize=6, color=ink)
                ax.text(xi, yi - 0.32, f"n={g['n']}", ha="center", va="center", fontsize=6, color=ink)
        ax.set_xlim(-0.5, len(conts) - 0.5)
        ax.set_ylim(-0.5, len(jobs) - 0.5)
        ax.set_xticks(range(len(conts)), [c_lab(c) for c in conts], fontsize=7.5, color=INK_2)
        ax.set_yticks(range(len(jobs)), [str(n) for n in jobs], fontsize=8, color=INK_2)
        ax.set_title(f"slack {s_lab(s)}", fontsize=9, color=INK)
        ax.set_xlabel("contention (peak ASAP demand / capacity)", fontsize=7.5, color=INK_2)
        for side in ax.spines.values():
            side.set_visible(False)
        ax.tick_params(length=0)
    axes[0].set_ylabel("jobs per instance", fontsize=8.5, color=INK_2)
    sm = plt.cm.ScalarMappable(norm=norm, cmap=cmap)
    cb = fig.colorbar(sm, ax=axes, fraction=0.025, pad=0.02)
    cb.set_label("mean gap % = (greedy - CP-SAT) / greedy", fontsize=7.5, color=INK_2)
    cb.ax.tick_params(labelsize=7, colors=INK_2)
    cb.outline.set_visible(False)
    fig.suptitle(
        f"Carbon gap of greedy over CP-SAT, mean with bootstrap 95% CI "
        f"(N={n_inst} per cell; * = CI excludes 0)",
        fontsize=9.5,
        color=INK,
    )
    p = out_dir / f"fig_b_gap_heatmap.{fmt}"
    fig.savefig(
        p, metadata=PDF_META if fmt == "pdf" else None, bbox_inches="tight", facecolor=SURFACE, dpi=150
    )
    plt.close(fig)
    written.append(p)

    # ---- runtime vs jobs: deterministic time and wall time ------------------
    det_limit = res["solver_params"]["max_deterministic_time"]
    rows = (("cpsat_det_time", "CP-SAT deterministic time"), ("cpsat_wall_s", "CP-SAT wall time, s"))
    fig, axes = plt.subplots(len(rows), len(conts), figsize=(3.2 * len(conts), 5.6), sharex=True)
    fig.patch.set_facecolor(SURFACE)
    for r, (key, ylabel) in enumerate(rows):
        for ci_, c_label in enumerate(conts):
            ax = axes[r][ci_]
            _style(ax)
            for k, s in enumerate(slacks):
                pts = [
                    next(
                        c
                        for c in cells
                        if c["n_jobs"] == n and c["contention"] == c_label and c["slack"] == s
                    )
                    for n in jobs
                ]
                med = [max(p[key]["median"], 1e-4) for p in pts]
                p95 = [max(p[key]["p95"], 1e-4) for p in pts]
                ax.plot(
                    jobs,
                    med,
                    color=SERIES[k],
                    marker=MARKERS[k],
                    markersize=5,
                    linewidth=2,
                    label=f"slack {s_lab(s)}, median",
                )
                ax.plot(
                    jobs,
                    p95,
                    color=SERIES[k],
                    marker=MARKERS[k],
                    markersize=3,
                    linewidth=1,
                    linestyle=(0, (3, 2)),
                    markerfacecolor=SURFACE,
                )
            if key == "cpsat_det_time":
                ax.axhline(det_limit, color=INK_2, linewidth=0.8, linestyle=":")
                ax.text(jobs[0], det_limit * 1.25, f"limit {det_limit:g}", fontsize=6.5, color=INK_2)
            ax.set_xscale("log")
            ax.set_yscale("log")
            ax.set_xticks(jobs, [str(n) for n in jobs])
            ax.minorticks_off()
            if r == 0:
                ax.set_title(f"contention {c_lab(c_label)}", fontsize=9, color=INK)
            if r == len(rows) - 1:
                ax.set_xlabel("jobs per instance", fontsize=8, color=INK_2)
            if ci_ == 0:
                ax.set_ylabel(ylabel, fontsize=8, color=INK_2)
    handles, labels = axes[0][0].get_legend_handles_labels()
    handles.append(plt.Line2D([], [], color=INK_2, linewidth=1, linestyle=(0, (3, 2))))
    labels.append("dashed: p95")
    fig.legend(
        handles, labels, loc="lower center", ncol=4, fontsize=7.5, frameon=False, bbox_to_anchor=(0.5, -0.03)
    )
    workers = res.get("run", {}).get("workers")
    fig.suptitle(
        f"CP-SAT runtime vs instance size (median, p95; N={n_inst} per point; "
        f"wall times measured with {workers} concurrent solves)",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout(rect=(0, 0.04, 1, 0.97))
    p = out_dir / f"fig_b_runtime.{fmt}"
    fig.savefig(
        p, metadata=PDF_META if fmt == "pdf" else None, bbox_inches="tight", facecolor=SURFACE, dpi=150
    )
    plt.close(fig)
    written.append(p)
    return written


MODE_LABEL = {
    "oracle": "oracle (actual CI)",
    "forecast": "NESO forecast (as returned by API)",
    "persistence": "persistence (actual, 24 h lag)",
}
METHOD_LABEL = {"cpsat": "CP-SAT", "greedy": "greedy"}
# Modes that use information from after the moment of planning (see the note at the top of README.md).
UNRELIABLE = ("forecast", "persistence")
WARN = "#a3261f"


def _mode_title(ax, mode: str) -> None:
    label = MODE_LABEL.get(mode, mode)
    if mode in UNRELIABLE:
        ax.set_title(f"{label}\n⚠ not reliable, being rerun", fontsize=8.5, color=WARN)
    else:
        ax.set_title(label, fontsize=8.5, color=INK)


def _savings(cell: dict) -> tuple[float | None, float | None, float | None]:
    s = cell["savings_pct"]
    return s["mean"], s["lo"], s["hi"]


def exp_a_figures(json_path: Path, out_dir: Path, fmt: str = "pdf") -> list[Path]:
    res = json.loads(Path(json_path).read_text(encoding="utf-8"))
    cells = res["cells"]
    ea = res["config"]["exp_a"]
    windows, modes, slacks, methods = ea["windows"], ea["modes"], ea["slack"], ea["methods"]
    n_inst = max(c["n_instances"] for c in cells)
    xs = list(range(len(slacks)))
    fig, axes = plt.subplots(
        len(windows), len(modes), figsize=(3.4 * len(modes), 2.9 * len(windows)), sharey=True
    )
    fig.patch.set_facecolor(SURFACE)
    for r, window in enumerate(windows):
        for c, mode in enumerate(modes):
            ax = axes[r][c]
            _style(ax)
            ax.axhline(0, color=INK_2, linewidth=0.8)
            for k, method in enumerate(methods):
                pts = [
                    next(
                        x
                        for x in cells
                        if x["window"] == window
                        and x["mode"] == mode
                        and x["method"] == method
                        and x["slack_ratio"] == s
                    )
                    for s in slacks
                ]
                mean = [_savings(p)[0] for p in pts]
                lo = [_savings(p)[1] if _savings(p)[1] is not None else _savings(p)[0] for p in pts]
                hi = [_savings(p)[2] if _savings(p)[2] is not None else _savings(p)[0] for p in pts]
                shift = (k - (len(methods) - 1) / 2) * 0.12
                xk = [x + shift for x in xs]
                ax.errorbar(
                    xk,
                    mean,
                    yerr=[
                        [m - a for m, a in zip(mean, lo, strict=True)],
                        [b - m for m, b in zip(mean, hi, strict=True)],
                    ],
                    color=SERIES[k],
                    marker=MARKERS[k],
                    markersize=4.5,
                    linewidth=1.6,
                    elinewidth=1,
                    capsize=2,
                    label=METHOD_LABEL.get(method, method),
                )
            ax.set_xticks(xs, [f"{s:g}" for s in slacks])
            if r == 0 or mode in UNRELIABLE:
                _mode_title(ax, mode)
            if r == len(windows) - 1:
                ax.set_xlabel("slack ratio", fontsize=8, color=INK_2)
            if c == 0:
                ax.set_ylabel(f"{window}: savings vs ASAP, %", fontsize=8, color=INK_2)
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="lower center",
        ncol=len(methods),
        fontsize=8,
        frameon=False,
        bbox_to_anchor=(0.5, -0.02),
    )
    fig.suptitle(
        f"Savings vs ASAP by slack and CI information (scored on actual CI; mean with bootstrap 95% CI; "
        f"N={n_inst}, {ea['n_jobs']} jobs, contention {ea['contention']:g})",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout(rect=(0, 0.04, 1, 0.96))
    p = out_dir / f"fig_a_savings.{fmt}"
    fig.savefig(
        p, metadata=PDF_META if fmt == "pdf" else None, bbox_inches="tight", facecolor=SURFACE, dpi=150
    )
    plt.close(fig)
    return [p]


def exp_c_figures(json_path: Path, out_dir: Path, fmt: str = "pdf") -> list[Path]:
    res = json.loads(Path(json_path).read_text(encoding="utf-8"))
    cells = res["cells"]
    windows, modes = res["config"]["exp_a"]["windows"], res["config"]["exp_a"]["modes"]
    bases = ["asap", "random_start", "latest_start"]
    n_inst = max(c["n_instances"] for c in cells)
    fig, axes = plt.subplots(1, len(modes), figsize=(3.4 * len(modes), 2.8), sharey=True, sharex=True)
    fig.patch.set_facecolor(SURFACE)
    for c, mode in enumerate(modes):
        ax = axes[c]
        _style(ax)
        ax.axvline(0, color=INK_2, linewidth=0.8)
        for k, window in enumerate(windows):
            cell = next(x for x in cells if x["window"] == window and x["mode"] == mode)
            shift = (k - (len(windows) - 1) / 2) * 0.22
            for yi, b in enumerate(bases):
                s = cell["savings_pct"][b]
                if s["mean"] is None:
                    continue
                lo = s["lo"] if s["lo"] is not None else s["mean"]
                hi = s["hi"] if s["hi"] is not None else s["mean"]
                ax.errorbar(
                    [s["mean"]],
                    [yi + shift],
                    xerr=[[s["mean"] - lo], [hi - s["mean"]]],
                    color=SERIES[k],
                    marker=MARKERS[k],
                    markersize=5,
                    elinewidth=1.2,
                    capsize=2,
                    linestyle="none",
                    label=window if yi == 0 else None,
                )
        ax.set_yticks(range(len(bases)), [b.replace("_", " ") for b in bases], fontsize=8)
        _mode_title(ax, mode)
        ax.set_xlabel("CP-SAT savings vs baseline, %", fontsize=8, color=INK_2)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="lower center",
        ncol=len(windows),
        fontsize=8,
        frameon=False,
        bbox_to_anchor=(0.5, -0.06),
    )
    fig.suptitle(
        f"CP-SAT savings depend on the counterfactual (slack {res['config']['exp_c']['slack']:g}; "
        f"mean with bootstrap 95% CI; N={n_inst} per window)",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout(rect=(0, 0.06, 1, 0.93))
    p = out_dir / f"fig_c_baselines.{fmt}"
    fig.savefig(
        p, metadata=PDF_META if fmt == "pdf" else None, bbox_inches="tight", facecolor=SURFACE, dpi=150
    )
    plt.close(fig)
    return [p]


README_CHARTS = ("fig_b_gap_heatmap.png", "fig_a_savings.png")


def readme_charts(results: Path) -> list[Path]:
    """The two charts shown in README.md, as PNG images."""
    with tempfile.TemporaryDirectory() as tmp:
        exp_b_figures(results / "exp_b_crossover.json", Path(tmp), "png")
        exp_a_figures(results / "exp_a_slack.json", Path(tmp), "png")
        return [Path(shutil.copyfile(Path(tmp) / name, results / name)) for name in README_CHARTS]


if __name__ == "__main__":
    import sys

    if sys.argv[1] == "--readme":
        for f in readme_charts(Path(__file__).resolve().parents[1] / "results"):
            print(f"wrote {f}")
        raise SystemExit(0)
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else src.parent
    fmt = sys.argv[3] if len(sys.argv) > 3 else "pdf"
    kind = json.loads(src.read_text(encoding="utf-8"))["experiment"]
    draw = {"B_crossover": exp_b_figures, "A_slack": exp_a_figures, "C_baseline": exp_c_figures}[kind]
    for f in draw(src, dst, fmt):
        print(f"wrote {f}")
