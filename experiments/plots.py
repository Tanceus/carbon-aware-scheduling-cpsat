"""Figures, drawn only from results/*.json (never from in-memory numbers).

Colour: categorical slots 1-4 of a palette validated for colour-vision
deficiency (blue, orange, aqua, yellow; adjacent-pair CVD and normal-vision
checks pass), each also given its own marker shape so identity never rests on
colour alone; aqua and yellow are below 3:1 contrast on the surface, so every
figure has a legend and the numbers are tabulated in results/SUMMARY.md.
Heatmaps use a single-hue sequential blue ramp, or a blue/red diverging ramp
with a grey midpoint when any value is negative.
"""

from __future__ import annotations

import json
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
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
MARKERS = ["o", "s", "^", "D"]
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
    sec = res["config"][res.get("section", "exp_b")]
    prefix = res.get("figure_prefix", "fig_b")
    resources = {
        "mix": "job mix, GPU + power capacity",
        "trace": "trace jobs, GPU capacity",
    }.get(sec.get("workload"), "GPU capacity")
    where = f"{res.get('window', 'winter')}, {resources}"
    if res.get("warm_start"):
        where += ", CP-SAT warm-started with greedy"
    jobs = sorted({c["n_jobs"] for c in cells})
    conts = list(sec["contention"])
    slacks = list(sec["slack"])
    n_inst = max(c["n_instances"] for c in cells)
    cont_vals = sec["contention"]
    slack_vals = sec["slack"]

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
        "Carbon gap of greedy over CP-SAT, mean with bootstrap 95% CI\n"
        f"(N={n_inst} per cell; * = CI excludes 0; {where})",
        fontsize=9.5,
        color=INK,
        y=1.0 + 0.55 / fig.get_figheight(),
    )
    p = out_dir / f"{prefix}_gap_heatmap.{fmt}"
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
        f"CP-SAT runtime vs instance size (median, p95; N={n_inst} per point)\n"
        f"wall times measured with {workers} concurrent solves; {where}",
        fontsize=9,
        color=INK,
    )
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    p = out_dir / f"{prefix}_runtime.{fmt}"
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
# Modes that use information from after the decision (LATE_NOTE in scripts/make_summary.py).
LATE_MODES = ("forecast", "persistence")
WARN = "#a3261f"


def _mode_title(ax, mode: str) -> None:
    late = mode in LATE_MODES
    label = MODE_LABEL.get(mode, mode) + ("\n⚠ uses later information" if late else "")
    ax.set_title(label, fontsize=8.5, color=WARN if late else INK)


METHOD_LABEL = {
    "cpsat": "CP-SAT",
    "greedy": "greedy",
    "wiesner_ni": "Wiesner non-interrupting (ignores capacity)",
    "wiesner_int": "Wiesner interrupting (ignores capacity)",
}


def _savings(cell: dict) -> tuple[float | None, float | None, float | None]:
    s = cell["savings_pct"]
    return s["mean"], s["lo"], s["hi"]


def scaling_figure(json_paths: list[Path], out_dir: Path, fmt: str = "pdf") -> Path:
    """Solve time (median, bar to the 95th percentile) and mean gap to greedy against job count."""
    results = [json.loads(Path(p).read_text(encoding="utf-8")) for p in json_paths]
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(7.0, 2.9))
    fig.patch.set_facecolor(SURFACE)
    for a in (ax, bx):
        _style(a)
        a.set_xscale("log")
        a.set_xlabel("jobs", fontsize=8, color=INK_2)
    k = 0
    for res in results:
        label = "trace jobs" if res["section"].endswith("trace") else "synthetic jobs"
        cells = sorted(res["cells"], key=lambda c: c["n_jobs"])
        x = [c["n_jobs"] for c in cells]
        color = SERIES[0] if label.startswith("synthetic") else SERIES[1]
        for name, key, line in (("CP-SAT", "cpsat_wall_s", "-"), ("greedy", "greedy_wall_s", ":")):
            mid = [c[key]["median"] for c in cells]
            up = [c[key]["p95"] - c[key]["median"] for c in cells]
            ax.errorbar(
                x,
                mid,
                yerr=[[0.0] * len(x), up],
                color=color,
                linestyle=line,
                marker=MARKERS[k % 2],
                markersize=4.5,
                linewidth=1.6,
                elinewidth=1,
                capsize=2,
                label=f"{name}, {label}",
            )
        g = [(c["n_jobs"], c["gap_pct"]) for c in cells if c["gap_pct"]["lo"] is not None]
        bx.errorbar(
            [n for n, _ in g],
            [v["mean"] for _, v in g],
            yerr=[[v["mean"] - v["lo"] for _, v in g], [v["hi"] - v["mean"] for _, v in g]],
            color=color,
            marker=MARKERS[k % 2],
            markersize=4.5,
            linewidth=1.6,
            elinewidth=1,
            capsize=2,
            label=label,
        )
        k += 1
        for a in (ax, bx):
            a.set_xticks(x, [str(n) for n in x])
            a.minorticks_off()
    ax.set_yscale("log")
    ax.set_ylabel("wall time per instance, s", fontsize=8, color=INK_2)
    bx.set_ylim(bottom=0)
    bx.set_ylabel("mean carbon gap of greedy, %", fontsize=8, color=INK_2)
    bx.set_xlim(ax.get_xlim())  # also where the largest size has no pairs
    for a in (ax, bx):
        a.legend(fontsize=7, frameon=False, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout()
    path = Path(out_dir) / f"fig_scaling.{fmt}"
    fig.savefig(path, metadata=PDF_META if fmt == "pdf" else None, facecolor=SURFACE, bbox_inches="tight")
    plt.close(fig)
    return path


def edge_figure(heuristics: list[Path], online: list[Path], out_dir: Path, fmt: str = "pdf") -> Path:
    """CP-SAT's gap to greedy, to the best heuristic, and online: high contention, loose slack."""

    def rows(path: Path) -> tuple[dict, list[dict]]:
        res = json.loads(Path(path).read_text(encoding="utf-8"))
        keep = [c for c in res["cells"] if c["contention"] == "high" and c["slack"] == "loose"]
        return res, sorted((c for c in keep if c["n_jobs"] >= 100), key=lambda c: c["n_jobs"])

    panels: list[tuple[str, list]] = [
        ("Offline, against greedy", []),
        ("Offline, against the best heuristic", []),
        ("Online, against the best heuristic", []),
    ]
    for p in heuristics:
        res, cells = rows(p)
        look = ("trace" if "trace" in res["source"] else "synthetic", "summer" in res["source"])
        for i, h in enumerate(("greedy", "best")):
            panels[i][1].append((*look, [(c["n_jobs"], c["versus"][h]["gap_pct"]) for c in cells]))
    for p in online:
        res, cells = rows(p)
        gaps = [(c["n_jobs"], c["gap_pct"]["best_heuristic"]) for c in cells]
        panels[2][1].append(("trace", "summer" in res["window"], gaps))
    sizes = sorted({n for _, runs in panels for *_, g in runs for n, _ in g})
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.2), sharey=True)
    fig.patch.set_facecolor(SURFACE)
    shift = {
        ("synthetic", False): -0.24,
        ("synthetic", True): -0.08,
        ("trace", False): 0.08,
        ("trace", True): 0.24,
    }
    for ax, (title, runs) in zip(axes, panels, strict=True):
        _style(ax)
        ax.grid(False, axis="x")
        ax.axhline(0, color=INK_2, linewidth=0.8)
        for jobs, summer, gaps in runs:
            k = 0 if jobs == "synthetic" else 1
            ax.errorbar(
                [sizes.index(n) + shift[jobs, summer] for n, _ in gaps],
                [g["mean"] for _, g in gaps],
                yerr=[[g["mean"] - g["lo"] for _, g in gaps], [g["hi"] - g["mean"] for _, g in gaps]],
                color=SERIES[k],
                marker=MARKERS[k],
                markersize=5,
                markerfacecolor=SURFACE if summer else SERIES[k],
                linestyle="none",
                elinewidth=1.2,
                label=f"{jobs} jobs, {'summer' if summer else 'winter'}",
            )
        ax.set_title(title, fontsize=8, color=INK)
        ax.set_xticks(range(len(sizes)), [str(n) for n in sizes])
        ax.set_xlim(-0.5, len(sizes) - 0.5)
        ax.set_xlabel("jobs", fontsize=8, color=INK_2)
    absent = [n for n in sizes if all(n != m for *_, g in panels[2][1] for m, _ in g)]
    for n in absent:
        axes[2].text(sizes.index(n), 0.35, "not run", fontsize=7, color=INK_2, ha="center")
    axes[0].set_ylabel("mean carbon gap, %", fontsize=8, color=INK_2)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles, labels, fontsize=7.5, frameon=False, ncol=4, loc="lower center", bbox_to_anchor=(0.5, 0.97)
    )
    fig.tight_layout()
    path = Path(out_dir) / f"fig_edge.{fmt}"
    fig.savefig(
        path, metadata=PDF_META if fmt == "pdf" else None, facecolor=SURFACE, bbox_inches="tight", dpi=200
    )
    plt.close(fig)
    return path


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
            if r == 0:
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
        ncol=min(len(methods), 2),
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


def exp_e_figures(json_path: Path, out_dir: Path, fmt: str = "pdf") -> list[Path]:
    """Two panels per window: CP-SAT savings vs ASAP (only cells where ASAP met
    every deadline) and the CP-SAT vs greedy gap, both against the variation
    factor. Stylized sensitivity, not a forecast. Drawn at the width of one text
    column (3.3 in), so the font sizes below are the sizes in print."""
    res = json.loads(Path(json_path).read_text(encoding="utf-8"))
    cells = res["cells"]
    ee = res["config"]["exp_e"]
    windows, factors = ee["windows"], ee["factors"]
    n_inst = max(c["n_instances"] for c in cells)
    xs = list(range(len(factors)))
    fig, axes = plt.subplots(len(windows), 2, figsize=(3.3, 1.45 * len(windows) + 0.85), sharex=True)
    fig.patch.set_facecolor(SURFACE)
    panels = (("savings_pct", "cpsat", "savings vs ASAP, %"), ("gap_pct", None, "gap over greedy, %"))
    # Colour and marker follow the (contention, slack) cell, never its rank among
    # the series that survive the filter.
    every = [(cl, sl) for cl in ee["contention"] for sl in ee["slack"]]
    for r, window in enumerate(windows):
        for col, (field, method, title) in enumerate(panels):
            ax = axes[r][col]
            _style(ax)
            ax.tick_params(labelsize=7, pad=2)
            ax.axhline(0, color=INK_2, linewidth=0.8)
            for k, (cl, sl) in enumerate(every):
                here = [
                    next(
                        c
                        for c in cells
                        if (c["window"], c["contention"], c["slack"], c["factor"]) == (window, cl, sl, f)
                    )
                    for f in factors
                ]
                if field == "savings_pct" and not all(c["savings_reported"] for c in here):
                    continue
                stats = [c[field][method] if method else c[field] for c in here]
                mean = [s["mean"] for s in stats]
                if any(m is None for m in mean):
                    continue
                lo = [s["lo"] if s["lo"] is not None else s["mean"] for s in stats]
                hi = [s["hi"] if s["hi"] is not None else s["mean"] for s in stats]
                shift = (k - (len(every) - 1) / 2) * 0.1
                ax.errorbar(
                    [x + shift for x in xs],
                    mean,
                    yerr=[
                        [m - a for m, a in zip(mean, lo, strict=True)],
                        [b - m for m, b in zip(mean, hi, strict=True)],
                    ],
                    color=SERIES[k],
                    marker=MARKERS[k],
                    markersize=3.5,
                    linewidth=1.2,
                    elinewidth=0.8,
                    capsize=1.5,
                )
            ax.set_xticks(xs, [f"{f:g}" for f in factors])
            if r == 0:
                ax.set_title(title, fontsize=7.5, color=INK, pad=4)
            if r == len(windows) - 1:
                ax.set_xlabel("variation factor", fontsize=7.5, color=INK_2, labelpad=2)
            if col == 0:
                ax.set_ylabel(window, fontsize=7.5, color=INK_2, labelpad=2)
    handles = [
        plt.Line2D(
            [],
            [],
            color=SERIES[k],
            marker=MARKERS[k],
            markersize=3.5,
            linewidth=1.2,
            label=f"contention {ee['contention'][cl]:g}, slack {ee['slack'][sl]:g}",
        )
        for k, (cl, sl) in enumerate(every)
    ]
    fig.legend(
        handles=handles,
        loc="lower center",
        ncol=2,
        fontsize=7,
        frameon=False,
        columnspacing=1.2,
        handlelength=1.8,
        borderaxespad=0.1,
    )
    fig.suptitle(
        f"Stylized sensitivity, not a forecast (N={n_inst}, {ee['n_jobs']} jobs)",
        fontsize=7.5,
        color=INK,
        y=0.99,
    )
    fig.tight_layout(rect=(0, 0.1, 1, 1.0), w_pad=0.8, h_pad=0.8, pad=0.3)
    p = out_dir / f"fig_e_sensitivity.{fmt}"
    # No tight bounding box: the page must stay exactly one column wide.
    fig.savefig(p, metadata=PDF_META if fmt == "pdf" else None, facecolor=SURFACE, dpi=200)
    plt.close(fig)
    return [p]


def payoff_figure(json_path: Path, out_dir: Path, fmt: str = "pdf") -> list[Path]:
    """Solve wall time (dot: median, line to the 95th percentile) against the mean gap,
    one dot per cell, one panel per run. Sized for a full text width, so no text is
    smaller than 7 pt in print."""
    res = json.loads(Path(json_path).read_text(encoding="utf-8"))
    titles = {
        "exp_b_crossover": "Experiment B, winter",
        "exp_b_crossover_summer": "Experiment B, summer",
        "exp_d_scale": "Experiment D, cold",
        "exp_d_scale_warm": "Experiment D, warm start",
    }
    slacks = {"tight": "tight", "med": "medium", "loose": "loose"}
    fig, axes = plt.subplots(1, len(titles), figsize=(7.0, 2.25), sharex=True, sharey=True)
    fig.patch.set_facecolor(SURFACE)
    for ax, (name, title) in zip(axes, titles.items(), strict=True):
        _style(ax)
        ax.axhline(0, color=INK_2, linewidth=0.8)
        for k, s in enumerate(slacks):
            for c in res["runs"][name]["cells"]:
                if c["slack"] != s or c["gap_pct"]["mean"] is None:
                    continue
                y = c["gap_pct"]["mean"]
                ax.plot(
                    [c["wall_s"]["median"], c["wall_s"]["p95"]],
                    [y, y],
                    color=SERIES[k],
                    linewidth=1,
                    alpha=0.6,
                )
                ax.plot(
                    c["wall_s"]["median"],
                    y,
                    color=SERIES[k],
                    marker=MARKERS[k],
                    markersize=5.5,
                    markeredgecolor=SURFACE,
                    markeredgewidth=0.7,
                    linestyle="none",
                )
        ax.set_xscale("log")
        ax.set_xticks([1e-2, 1, 1e2, 1e4])
        ax.minorticks_off()
        ax.set_title(title, fontsize=8, color=INK)
        ax.tick_params(labelsize=7)
        ax.set_xlabel("solve wall time, s", fontsize=7.5, color=INK_2)
    axes[0].set_ylabel("mean gap, %", fontsize=7.5, color=INK_2)
    handles = [
        plt.Line2D(
            [],
            [],
            color=SERIES[k],
            marker=MARKERS[k],
            markersize=5.5,
            linestyle="none",
            label=f"{slacks[s]} slack",
        )
        for k, s in enumerate(slacks)
    ]
    handles.append(plt.Line2D([], [], color=INK_2, linewidth=1, label="median to 95th percentile"))
    fig.legend(handles=handles, loc="lower center", ncol=4, fontsize=7.5, frameon=False, borderaxespad=0.2)
    fig.tight_layout(rect=(0, 0.08, 1, 1), w_pad=0.6)
    p = out_dir / f"fig_payoff.{fmt}"
    fig.savefig(p, metadata=PDF_META if fmt == "pdf" else None, facecolor=SURFACE, dpi=200)
    plt.close(fig)
    return [p]


# Points at which scripts/extract_trace.py evaluates the distributions.
TRACE_DURATION_GRID = list(range(0, 97))
TRACE_GPU_GRID = [
    0.01,
    0.02,
    0.05,
    0.1,
    0.2,
    0.25,
    0.3,
    0.5,
    0.75,
    1,
    2,
    3,
    4,
    6,
    8,
    12,
    16,
    20,
    32,
    50,
    100,
    200,
    400,
]


def trace_workload_figure(json_path: Path, out_dir: Path, fmt: str = "pdf") -> list[Path]:
    """Trace jobs against synthetic jobs: duration, GPU request, release hour."""
    res = json.loads(Path(json_path).read_text(encoding="utf-8"))
    sets = (("trace", "trace", "-"), ("synthetic", "synthetic", "--"))
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.2))
    fig.patch.set_facecolor(SURFACE)
    for k, (key, label, dash) in enumerate(sets):
        w = res[key]
        style = {"color": SERIES[k], "linestyle": dash, "linewidth": 1.8, "label": label}
        hours = [s / 2 for s in res["grids"]["duration_slots"]]
        axes[0].step(hours, [100 * v for v in w["duration_cdf"]], where="post", **style)
        axes[1].step(res["grids"]["gpus"], [100 * v for v in w["gpu_cdf"]], where="post", **style)
        axes[2].plot(range(24), [100 * v for v in w["release_share_by_hour"]], **style)
    for ax in axes:
        _style(ax)
        ax.tick_params(labelsize=7)
        ax.set_ylim(bottom=0)
    axes[0].set_xticks([0, 12, 24, 36, 48])
    axes[1].set_xscale("log")
    axes[1].set_xticks([0.01, 0.1, 1, 10, 100], ["0.01", "0.1", "1", "10", "100"])
    axes[1].minorticks_off()
    axes[2].set_xticks([0, 6, 12, 18, 23])
    for ax, xlab, title in zip(
        axes,
        ("run time, h (rounded up to slots)", "GPUs requested", "release hour (local time)"),
        ("jobs up to this run time, %", "jobs up to this request, %", "jobs released in this hour, %"),
        strict=True,
    ):
        ax.set_xlabel(xlab, fontsize=7.5, color=INK_2)
        ax.set_title(title, fontsize=8, color=INK)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=2, fontsize=7.5, frameon=False, borderaxespad=0.2)
    fig.tight_layout(rect=(0, 0.08, 1, 1), w_pad=0.8)
    p = out_dir / f"fig_trace_workload.{fmt}"
    fig.savefig(p, metadata=PDF_META if fmt == "pdf" else None, facecolor=SURFACE, dpi=200)
    plt.close(fig)
    return [p]


if __name__ == "__main__":
    import sys

    src = Path(sys.argv[1])
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else src.parent
    fmt = sys.argv[3] if len(sys.argv) > 3 else "pdf"
    kind = json.loads(src.read_text(encoding="utf-8"))["experiment"]
    draw = {
        "B_crossover": exp_b_figures,
        "D_scale": exp_b_figures,
        "B_crossover_trace": exp_b_figures,
        "trace_workload": trace_workload_figure,
        "A_slack": exp_a_figures,
        "C_baseline": exp_c_figures,
        "E_sensitivity": exp_e_figures,
    }[kind]
    for f in draw(src, dst, fmt):
        print(f"wrote {f}")
