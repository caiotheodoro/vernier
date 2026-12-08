"""Draw the README figure from `data/wave4_analysis.json`. Standard library only.

    python3 scripts/make_readme_figure.py           write both SVGs
    python3 scripts/make_readme_figure.py --check   exit 1 if the committed SVGs are stale

The figure sets each published prevalence beside the PPI++ estimate and interval this
repository measured against human gold, for the three compared corpora and both tasks.
`AGENTS.md` rule 2 applies: every number drawn is formatted from a key of the result file,
with the same two-decimal percent format as `scripts/export_paper_tables.py`, so the figure
and `paper/generated/prevalence.tex` cannot disagree. Nothing is typed by hand; the axis
gridlines are positions, not measurements.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
_SOURCE = _ROOT / "data" / "wave4_analysis.json"
_OUT = _ROOT / "docs" / "assets"
_NAME = "fig-prevalence"

_CORPUS_LABEL = {
    "egocentric-10k": "Egocentric-10K",
    "ego4d": "Ego4D",
    "epic-kitchens-100": "EPIC-KITCHENS-100",
}
_TASK_LABEL = {"hand_count": "≥1 hand", "manipulation": "Active manipulation"}
_THEMES = {
    "light": {"ink": "#111111", "muted": "#666660"},
    "dark": {"ink": "#fffff5", "muted": "#9a9a90"},
}
_FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"

_W = 880
_SIZE = 23  # 10 px when the README shows the figure 390 px wide
_PLOT_L, _PLOT_R = 272, 552  # the percent axis
_COL_PUBLISHED, _COL_MEASURED = 634, 872  # right edges of the two number columns
_GROUP_Y = (116, 292)  # baseline of each task heading
_ROW_STEP = 40
_GRID_STEP = 20


def _pct(x: float) -> str:
    return f"{x * 100:.2f}"


def _rows(data: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Task -> one block per corpus, in the order the result file lists them."""
    by_task: dict[str, list[dict[str, Any]]] = {task: [] for task in _TASK_LABEL}
    for arm in data["ppi"].values():
        for task, block in arm.items():
            by_task[task].append(block)
    return by_task


def render(data: dict[str, Any], theme: str) -> str:
    c = _THEMES[theme]
    by_task = _rows(data)
    blocks = [b for group in by_task.values() for b in group]
    levels = {b["ppi"]["ci"]["level"] for b in blocks}
    methods = {b["ppi"]["method"] for b in blocks}
    if len(levels) != 1 or len(methods) != 1 or any(b["ppi"]["clustered"] for b in blocks):
        raise SystemExit("the PPI blocks no longer share one method, level and iid design; redraw")
    level, method = f"{levels.pop():.0%}", methods.pop().upper()

    lowest = min(min(b["ppi"]["ci"]["lo"], b["published"]) for b in blocks) * 100
    axis_lo = float(int(lowest // 10) * 10)
    axis_hi = 100.0

    def x(percent: float) -> float:
        return _PLOT_L + (percent - axis_lo) / (axis_hi - axis_lo) * (_PLOT_R - _PLOT_L)

    def text(px: float, py: float, s: str, fill: str, anchor: str = "start") -> str:
        return (
            f'<text x="{px:g}" y="{py:g}" fill="{fill}" font-size="{_SIZE}" '
            f'text-anchor="{anchor}">{s}</text>'
        )

    gold = [[str(b["ppi"]["n_gold"]) for b in group] for group in by_task.values()]
    if any(g != gold[0] for g in gold):
        raise SystemExit("gold counts now differ between tasks; the footnote needs a column")
    last_row = _GROUP_Y[-1] + _ROW_STEP * len(gold[-1])
    axis_y = last_row + 30
    note_y = axis_y + 76
    height = note_y + 16
    summary = "; ".join(
        f"{_CORPUS_LABEL[b['corpus']]} {_TASK_LABEL[b['task']].lower()} published "
        f"{_pct(b['published'])}, measured {_pct(b['ppi']['value'])} "
        f"[{_pct(b['ppi']['ci']['lo'])}, {_pct(b['ppi']['ci']['hi'])}], gold n {b['ppi']['n_gold']}"
        for b in blocks
    )
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_W} {height}" role="img" '
        f'font-family="{_FONT}">',
        f"<title>Published prevalence against {method} estimate and {level} iid interval, "
        f"percent of frames: {summary}</title>",
        text(8, 34, "Published figure against measured interval", c["ink"]),
        text(8, 66, f"Percent of frames. Measured: {method} on human gold, {level} iid.", c["muted"]),
        text(_COL_PUBLISHED, _GROUP_Y[0], "published", c["muted"], "end"),
        text(_COL_MEASURED, _GROUP_Y[0], "measured", c["muted"], "end"),
    ]
    grid = axis_lo + (-axis_lo % _GRID_STEP)
    while grid <= axis_hi:
        out.append(
            f'<path fill="{c["muted"]}" d="M{x(grid) - 0.5:.1f} {axis_y}h1v8h-1z"/>'
            + text(x(grid), axis_y + 32, f"{grid:.0f}", c["muted"], "middle")
        )
        grid += _GRID_STEP
    out.append(
        f'<path fill="{c["muted"]}" d="M{_PLOT_L} {axis_y}h{_PLOT_R - _PLOT_L}v1h-{_PLOT_R - _PLOT_L}z"/>'
    )
    note = f"Human gold labels per corpus, in row order: {', '.join(gold[0])}."
    out.append(text(8, note_y, note, c["muted"]))
    for (task, group), head_y in zip(by_task.items(), _GROUP_Y):
        out.append(text(8, head_y, _TASK_LABEL[task], c["muted"]))
        for n, b in enumerate(group, start=1):
            y = head_y + _ROW_STEP * n
            mid = y - 8  # the optical middle of the row's text
            p = b["ppi"]
            lo, hi = x(p["ci"]["lo"] * 100), x(p["ci"]["hi"] * 100)
            out += [
                text(8, y, _CORPUS_LABEL[b["corpus"]], c["ink"]),
                # the published figure: one tick on the upper scale, no width
                f'<path fill="{c["ink"]}" d="M{x(b["published"] * 100) - 2:.1f} {mid - 18}h4v16h-4z"/>',
                # the measured interval: a span on the lower scale, with its estimate
                f'<path fill="none" stroke="{c["muted"]}" stroke-width="3" '
                f'd="M{lo:.1f} {mid + 6}H{hi:.1f}M{lo:.1f} {mid}v12M{hi:.1f} {mid}v12"/>',
                f'<circle cx="{x(p["value"] * 100):.1f}" cy="{mid + 6}" r="5.5" fill="{c["ink"]}"/>',
                text(_COL_PUBLISHED, y, _pct(b["published"]), c["ink"], "end"),
                text(
                    _COL_MEASURED,
                    y,
                    f"{_pct(p['value'])} [{_pct(p['ci']['lo'])}, {_pct(p['ci']['hi'])}]",
                    c["ink"],
                    "end",
                ),
            ]
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    data = json.loads(_SOURCE.read_text())
    stale = []
    for theme in _THEMES:
        path = _OUT / f"{_NAME}-{theme}.svg"
        svg = render(data, theme)
        if "--check" in args:
            if not path.exists() or path.read_text() != svg:
                stale.append(path.name)
        else:
            _OUT.mkdir(parents=True, exist_ok=True)
            path.write_text(svg)
            print(f"wrote {path.relative_to(_ROOT)}")
    if stale:
        print("stale: " + ", ".join(stale) + "; run python3 scripts/make_readme_figure.py")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
