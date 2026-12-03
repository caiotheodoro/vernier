"""Generate the paper's numeric tables as LaTeX, straight from the committed result files.

`AGENTS.md` rule 2 says every figure in prose cites the file that produces it, and
`scripts/check_prose_figures.py` (D081) enforces that for markdown and LaTeX prose by pinning
literals. Numeric tables are never hand-typed in `paper/vernier.tex`; they are emitted here
from `data/*.json` (including `data/cluster_posthoc.json`, D091/D092) and
`space/public/data/{frames,stats}.json`, and pulled in with `\\input`.

Every table is a `booktabs` `tabular` with no surrounding `table` environment, so the paper
controls placement, captions and labels.

Figures are generated the same way, as `tikzpicture` bodies (`fig_*.tex`). They plot numbers
out of the result files and nothing else: no video frame is ever embedded (`docs/ETHICS.md`
section 4). `macros.tex` carries every figure the prose needs as a `\\vernier...` macro, so a
number in a sentence is never typed either; it is separate from `provenance.tex` because that
file changes with every commit and this one only changes when a result does.

`artifact_sources.tex` and `source_digests.tex` are the paper's provenance appendix: which
committed files each generated table and figure reads, recorded by running its builder
(`_sources_read`), and the size and SHA-256 of each of those files.

Blocks that another script may not have produced yet (`vendor_agreement_and_h5` and
`h6_a8_baseline` in `data/wave4_analysis.json`, and the whole of `data/inter_rater_v2.json`)
are optional: absent, their macros and tables are not emitted; present, every expected field
must resolve or the export fails by name. Nothing is ever filled in with a default.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
_DATA = _ROOT / "data"
_OUT = _ROOT / "paper" / "generated"
_INTER_RATER_V2 = _DATA / "inter_rater_v2.json"

_CORPUS_LABEL = {
    "G200-ego": "Egocentric-10K",
    "G200-ego4d": "Ego4D",
    "G200-epic": "EPIC-KITCHENS-100",
    "egocentric-10k": "Egocentric-10K",
    "ego4d": "Ego4D",
    "epic-kitchens-100": "EPIC-KITCHENS-100",
}
_TASK_LABEL = {"hand_count": "$\\geq$1 hand", "manipulation": "active manipulation"}
_M1_DYNAMIC_FLOOR = "unlabelled_plus_gold_cluster_floor_half_width_pp"
_M1_SUFFIX = {"low_0.02": "Low", "matched_ego_anova": "Matched", "high_0.10": "High"}


def _tex_escape(s: str) -> str:
    """Underscores are subscript operators in TeX; the verdict string carries one."""
    return s.replace("_", r"\_")


def _pct(x: float) -> str:
    return f"{x * 100:.2f}"


def _fmt_p(p: float) -> str:
    if p < 1e-4:
        exp = math.floor(math.log10(p))
        mant = p / (10**exp)
        return f"${mant:.1f}\\times 10^{{{exp}}}$"
    return f"{p:.4f}"


# Every committed result file the paper reads, by the key the builders use for it.
_SOURCES: dict[str, Path] = {
    "r2": _INTER_RATER_V2,
    "e2": _DATA / "e2_full_n10000.json",
    "e100k": _DATA / "e2_100k_eval.json",
    "e5": _DATA / "e5_full_n2000.json",
    "wave4": _DATA / "wave4_analysis.json",
    "rung1": _DATA / "rung1_distillation.json",
    "margin": _DATA / "margin_exploratory.json",
    "h2u": _DATA / "h2_design_effect.S10k-U.json",
    "h2s": _DATA / "h2_design_effect.S10k-S.json",
    "posthoc": _DATA / "cluster_posthoc.json",
    "net": _DATA / "net_overcall_posthoc.json",
    "rev": _DATA / "rater_review_sensitivity_posthoc.json",
    "dep": _DATA / "judge_error_dependence_posthoc.json",
    "cov": _DATA / "ppi_coverage_posthoc.json",
    "djc": _DATA / "deff_jackknife_coverage_posthoc.json",
    "stats": _ROOT / "space" / "public" / "data" / "stats.json",
    "card": _ROOT / "MEASUREMENT_CARD.json",
}
_PAPER_TEX = _ROOT / "paper" / "vernier.tex"
_FRAMES = _ROOT / "space" / "public" / "data" / "frames.json"
_STORED_LABELS = _DATA / "rung1_stored_labels.json"

# Large files two appendix builders read straight from disk rather than through `_load`. Each
# read is logged while `_sources_read` is watching, so the provenance table sees it.
_disk_reads: list[Path] | None = None


@functools.lru_cache(maxsize=None)
def _parse_json(path: Path) -> Any:
    return json.loads(path.read_bytes())


def _read_committed(path: Path) -> Any:
    """A committed file read outside `_load`. Treat the result as read-only: it is cached."""
    if _disk_reads is not None:
        _disk_reads.append(path)
    return _parse_json(path)


@functools.lru_cache(maxsize=None)
def _digest(path: Path) -> tuple[int, str]:
    """(bytes, SHA-256) of a committed file as it sits on disk."""
    raw = path.read_bytes()
    return len(raw), hashlib.sha256(raw).hexdigest()


def _load() -> dict[str, Any]:
    """Every committed result file the paper reads. `r2` is None until R2 has labelled.
    `paper_tex` is the paper source, read for its float labels only."""
    d: dict[str, Any] = {
        key: json.loads(path.read_text()) if key != "r2" or path.exists() else None
        for key, path in _SOURCES.items()
    }
    d["paper_tex"] = _PAPER_TEX.read_text()
    return d


def _replication(d: dict[str, Any]) -> str:
    rows = []
    for label, block, key in (
        ("Egocentric-10K", d["e2"]["H1"], "observed_P0a"),
        ("Egocentric-100K", d["e100k"]["published_comparison"], "observed_P0a"),
    ):
        for task, name in (
            ("hand_ge1_rate", "$\\geq$1 hand"),
            ("hand_eq2_rate", "2 hands"),
            ("active_manipulation_rate", "active manipulation"),
        ):
            b = block[task]
            mark = "" if b["within_2pp_tolerance"] else "$^{\\dagger}$"
            rows.append(
                f"{label} & {name} & {_pct(b[key])} & {_pct(b['published'])} & "
                f"{b['diff_pp']:.2f}{mark} \\\\"
            )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{llrrr}\n\\toprule\n"
        "release & figure & Qwen3-VL (\\%) & published (\\%) & diff (pp) \\\\\n\\midrule\n"
        f"{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _error_direction(d: dict[str, Any]) -> str:
    """Both judges against the single rater (n=153), vendor's own stored labels first (D092).

    Binary indicator rows come first because they match the published estimands; ternary hand
    count and one-against-two confusions sit underneath.
    """
    judges = d["posthoc"]["error_direction_both_judges"]["judges"]
    rows: list[str] = []
    for jkey, jlabel in (
        ("gemini-2.5-flash", "gemini-2.5-flash (vendor)"),
        ("qwen3-vl", "Qwen3-VL (open)"),
    ):
        ov = judges[jkey]["overall"]
        g, m, h = ov["hand_ge1"], ov["manipulation"], ov["hand_count_ternary"]
        if rows:
            rows.append("\\midrule")
        for tlabel, b in (("$\\geq$1 hand", g), ("active manipulation", m)):
            ow, uw = b["over_wilson"], b["under_wilson"]
            rows.append(
                f"{jlabel} & {tlabel} & {b['over']}/{b['at_risk_over']} & "
                f"{ow['rate_pct']:.1f} [{ow['lo_pct']:.1f}, {ow['hi_pct']:.1f}] & "
                f"{b['under']}/{b['at_risk_under']} & "
                f"{uw['rate_pct']:.1f} [{uw['lo_pct']:.1f}, {uw['hi_pct']:.1f}] & "
                f"{_fmt_p(b['fisher_p'])} \\\\"
            )
        rows.append(
            f"{jlabel} & hand count, ternary & {h['over']}/{h['at_risk_over']} & --- & "
            f"{h['under']}/{h['at_risk_under']} & --- & --- \\\\"
        )
        rows.append(
            f"\\quad of which 1$\\leftrightarrow$2 & & {h['one_to_two']} (1$\\to$2) & --- & "
            f"{h['two_to_one']} (2$\\to$1) & --- & --- \\\\"
        )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}llrlrlr@{}}\n\\toprule\n"
        "judge & task & over & rate (95\\% CI) & under & rate (95\\% CI) & Fisher $p$ \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _disagreement_tags(d: dict[str, Any]) -> str:
    """Structured breakdown of disagreements by rubric edge-case tag (n=153)."""
    judges = d["posthoc"]["error_direction_both_judges"]["judges"]
    tag_cols = ("other-person", "blur", "edge", "self-contact", "between-actions", "idle-grip", "untagged")
    rows: list[str] = []
    for jkey, jlabel in (("gemini-2.5-flash", "gemini-2.5-flash"), ("qwen3-vl", "Qwen3-VL")):
        tb = judges[jkey]["disagreement_tags"]
        for tkey, tlabel in (("hand_ge1", "$\\geq$1 hand"), ("manipulation", "manipulation")):
            block = tb[tkey]
            for direction, n_key, tags_key in (("over", "over_n", "over_tags"), ("under", "under_n", "under_tags")):
                n_val = block[n_key]
                if n_val == 0:
                    continue
                counts = " & ".join(str(block[tags_key].get(c, 0)) for c in tag_cols)
                rows.append(f"{jlabel} & {tlabel} & {direction} & {n_val} & {counts} \\\\")
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}lllr rrrrrrr@{}}\n\\toprule\n"
        "judge & task & dir. & $n$ & other & blur & edge & self & betw. & idle & none \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _prevalence(d: dict[str, Any]) -> str:
    rows = []
    for arm, tasks in d["wave4"]["ppi"].items():
        for task, block in tasks.items():
            p = block["ppi"]
            rows.append(
                f"{_CORPUS_LABEL[arm]} & {_TASK_LABEL[task]} & {_pct(block['published'])} & "
                f"{_pct(block['naive']['value'])} & {_pct(p['value'])} & "
                f"[{_pct(p['ci']['lo'])}, {_pct(p['ci']['hi'])}] & {p['n_gold']} \\\\"
            )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}llrrrlr@{}}\n\\toprule\n"
        "corpus & task & published & judge & PPI++ & 95\\% iid CI & $n_{\\text{gold}}$ \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _vendor_prevalence(d: dict[str, Any]) -> str:
    """Gold-corrected prevalence with the vendor's stored labels over N=9,800 per corpus."""
    v = d["margin"]["vendor_full_arm"]["prevalence"]
    arm_of = {"egocentric-10k": "G200-ego", "epic-kitchens-100": "G200-epic", "ego4d": "G200-ego4d"}
    order = ["egocentric-10k", "epic-kitchens-100", "ego4d"]
    rows = []
    for corpus in order:
        for task in ("hand_count", "manipulation"):
            b = v[corpus][task]
            published = d["wave4"]["ppi"][arm_of[corpus]][task]["published"]
            rows.append(
                f"{_CORPUS_LABEL[corpus]} & {_TASK_LABEL[task]} & {_pct(published)} & {_pct(b['value'])} & "
                f"[{_pct(b['ci']['lo'])}, {_pct(b['ci']['hi'])}] & {b['n_gold']} & {b['n_unlabelled']:,} \\\\"
            )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}llrrlrr@{}}\n\\toprule\n"
        "corpus & task & published & corrected & 95\\% iid CI & $n_{\\text{gold}}$ & $N$ \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _margins(d: dict[str, Any]) -> str:
    """Published margin vs gold-corrected margin for both the vendor full arm and the open judge."""
    short_task = {"hand_count": "$\\geq$1 hand", "manipulation": "manipulation"}
    rows: list[str] = []
    for arm_label, block in (
        ("vendor ($N{=}9{,}800$)", d["margin"]["vendor_full_arm"]["comparisons"]),
        ("open ($N{\\approx}140$)", d["margin"]["comparisons"]),
    ):
        if rows:
            rows.append("\\midrule")
        for key, comp in block.items():
            other = "EPIC-KITCHENS-100" if "epic" in key else "Ego4D"
            for task, m in comp.items():
                inside = "yes" if m["published_inside_corrected_ci"] else "no"
                sizing = m["gold_per_arm_to_exclude_published"]
                n_req = str(sizing["gold_per_arm"]) if sizing["achievable_by_labelling_alone"] else "floor"
                rows.append(
                    f"{arm_label} & {other} & {short_task[task]} & {_signed(m['published_margin_pp'])} & "
                    f"{_signed(m['corrected_margin_pp'])} & "
                    f"[{_signed(m['ci_pp']['lo'])}, {_signed(m['ci_pp']['hi'])}] & {inside} & {n_req} \\\\"
                )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}lllrrlcr@{}}\n\\toprule\n"
        "model arm & vs. & task & pub. & corr. & 95\\% iid CI & in CI & $n$/arm \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _design_effect(d: dict[str, Any]) -> str:
    """Raw-corpus iid vs worker-clustered vs factory-clustered intervals and exact ANOVA ICC."""
    rc = d["posthoc"]["raw_corpus_clustering"]
    rows: list[str] = []
    for draw in ("S10k-U", "S10k-S"):
        if rows:
            rows.append("\\midrule")
        for task, name in (
            ("hand_ge1", "$\\geq$1 hand"),
            ("hand_eq2", "2 hands"),
            ("active_manipulation", "manipulation"),
        ):
            t = rc[draw]["tasks"][task]
            iid = t["iid_ci"]
            wk = t["worker_ci"]
            rows.append(
                f"{draw} & {name} & {_pct(t['point_estimate'])} & "
                f"[{_pct(iid['lo'])}, {_pct(iid['hi'])}] & "
                f"[{_pct(wk['lo'])}, {_pct(wk['hi'])}] & "
                f"{t['worker_deff']:.2f} & {t['worker_anova']['icc']:.3f} & "
                f"{t['factory_deff']:.2f} \\\\"
            )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}llrllrrr@{}}\n\\toprule\n"
        "draw & figure & rate & iid 95\\% CI & worker 95\\% CI & deff$_w$ & $\\hat{\\rho}_w$ & deff$_f$ \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _m1_rho_tex(entry: dict[str, Any]) -> str:
    """The Model 1 row's rho, printed from the file: grid points as typed, the matched one to 3 dp."""
    if entry["scenario"] == "matched_ego_anova":
        return f"$\\rho{{=}}\\hat{{\\rho}}_{{\\text{{ego}}}}{{=}}{entry['rho_epic']:.3f}$"
    return f"$\\rho{{=}}{entry['rho_epic']:.2f}$"


def _m1_floor_pp(entry: dict[str, Any]) -> float:
    """Half-width no amount of gold labelling removes under Model 1.

    Once `scripts/cluster_posthoc.py` sizes Model 1 with a gold design effect that grows with
    n, the floor includes the gold-cluster term and is reported under its own key; that is the
    floor the table shows. Before that, only the unlabelled-pool floor exists.
    """
    sz = entry["gold_per_arm_to_exclude_published"]
    for holder in (sz, entry):
        if _M1_DYNAMIC_FLOOR in holder:
            return float(holder[_M1_DYNAMIC_FLOOR])
    return float(sz["floor_half_width_pp"])


def _cluster_sensitivity(d: dict[str, Any]) -> str:
    """Post-hoc cluster-sensitivity table for the vendor full-arm EPIC manipulation margin (D092)."""
    m = d["posthoc"]["evaluation_cluster_sensitivity"]["arms"]["vendor_full_arm"][
        "egocentric_minus_epic_margin"
    ]["manipulation"]
    rows = [
        (
            "Registered iid (lower bound on width)",
            f"[{_signed(m['iid_ci_pp']['lo'])}, {_signed(m['iid_ci_pp']['hi'])}]",
            f"{m['iid_ci_pp']['se_pp']:.2f}",
            f"{m['iid_gold_per_arm']['floor_half_width_pp']:.2f}",
            str(m["iid_gold_per_arm"]["gold_per_arm"]),
        ),
    ]
    k_epic = d["posthoc"]["evaluation_cluster_sensitivity"]["epic_participants_K"]
    for entry in m["model1_epic_k37_grid"]:
        sz = entry["gold_per_arm_to_exclude_published"]
        n_req = str(sz["gold_per_arm"]) if sz["achievable_by_labelling_alone"] else "unachievable"
        rows.append(
            (
                f"Post hoc M1: worker-scaled + EPIC $K{{=}}{k_epic}$ ({_m1_rho_tex(entry)})",
                f"[{_signed(entry['margin_ci_pp']['lo'])}, {_signed(entry['margin_ci_pp']['hi'])}]",
                f"{entry['margin_ci_pp']['se_pp']:.2f}",
                f"{_m1_floor_pp(entry):.2f}",
                n_req,
            )
        )
    m2 = m["model2_direct_deff"]
    sz2 = m2["gold_per_arm_to_exclude_published"]
    rows.append(
        (
            f"Post hoc M2: direct $\\sqrt{{\\text{{deff}}_{{\\max}}}}$ scaling (deff={m2['deff_multiplier']:.2f})",
            f"[{_signed(m2['ci_pp']['lo'])}, {_signed(m2['ci_pp']['hi'])}]",
            f"{m2['ci_pp']['se_pp']:.2f}",
            f"{sz2['floor_half_width_pp']:.2f}",
            str(sz2["gold_per_arm"]),
        )
    )
    body = "\n".join(f"{a} & {b} & {c} & {e} & {f} \\\\" for a, b, c, e, f in rows)
    return (
        "\\begin{tabular}{@{}llrrr@{}}\n\\toprule\n"
        f"variance assumption (point ${m['corrected_margin_pp']:+.2f}$\\,pp vs.\\ "
        f"${m['published_margin_pp']:+.2f}$\\,pp) & 95\\% CI (pp) & SE & floor & $n$/arm \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _ledger(d: dict[str, Any]) -> str:
    """Appendix A: all pre-registered hypotheses with their threshold and observed outcome."""
    w, e5, r1, m = d["wave4"], d["e5"], d["rung1"], d["margin"]
    h2max = max(d["h2u"]["design_effect_max"], d["h2s"]["design_effect_max"])
    rows = [
        ("H8", "participant counts differ across corpora", "computable, no bar",
         "58.2$\\times$", "reported"),
        ("H1", "all three figures within $\\pm$2\\,pp (open judge)", "$\\pm$2\\,pp",
         f"{d['e2']['H1']['hand_eq2_rate']['diff_pp']:.2f}\\,pp on 2 hands", "fails"),
        ("H1b", "P0a vs.\\ P0b manipulation disagree by $\\geq$1\\,pp", "$\\geq$1\\,pp",
         f"{d['e2']['H1b']['diff_pp']:.2f}\\,pp", "null"),
        ("H2", "design effect over worker id $\\geq$ 2", "$\\geq$ 2",
         f"{h2max:.2f} max", "fails"),
        ("H3", "manipulation prompt spread $\\geq$ 5\\,pp", "$\\geq$ 5\\,pp",
         f"{e5['H3']['manipulation_spread_pp']:.2f}\\,pp", "fails"),
        ("H4", "AC1 higher on hand count than manipulation", "direction",
         f"{w['H4']['hand_count']['ac1']:.3f} vs {w['H4']['manipulation']['ac1']:.3f}", "reversed"),
        ("H5", "judge error higher on EPIC by $\\geq$ 5\\,pp", "$\\geq$ 5\\,pp",
         f"{_signed(w['H5']['diff_pp'])}\\,pp", "fails"),
        ("H6", "agreement floor 0.80 at coverage $\\geq$ 0.70", "0.80 at 0.70",
         f"fidelity {r1['fidelity_vs_gemini_2_5_flash']:.3f}", "fails"),
        ("H7", "calibration not measurable on published protocol", "n/a",
         f"ECE {w['H7_calibration']['hand_count']['ece']:.3f}", "degenerate"),
    ]
    body = "\n".join(f"{h} & {claim} & {thr} & {obs} & {verdict} \\\\" for h, claim, thr, obs, verdict in rows)
    vm = m["vendor_full_arm"]["comparisons"]["egocentric-10k_minus_epic-kitchens-100"]["manipulation"]
    body += (
        "\n\\midrule\n\\multicolumn{5}{l}{\\emph{Not pre-registered, reported as exploratory:}} \\\\\n"
        f"--- & gold-corrected margin vs.\\ EPIC (vendor arm) & none & "
        f"{_signed(vm['corrected_margin_pp'])}\\,pp & unresolved \\\\"
    )
    return (
        # ragged right: a justified narrow cell stretches "computable, no bar" across its column
        "\\begin{tabular}{@{}l>{\\raggedright\\arraybackslash}p{0.34\\linewidth}"
        ">{\\raggedright\\arraybackslash}p{0.15\\linewidth}"
        ">{\\raggedright\\arraybackslash}p{0.20\\linewidth}l@{}}\n"
        "\\toprule\n"
        "id & pre-registered claim & threshold & observed & outcome \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


_PROVENANCE_PATH = "paper/generated/provenance.tex"
_REV_LENGTH = 12
_REV_LINE = re.compile(r"\\newcommand\{\\vernierGitRev\}\{([^}]*)\}")


def _git_out(root: Path, *args: str) -> str | None:
    done = subprocess.run(["git", *args], capture_output=True, text=True, cwd=root)
    return done.stdout.strip() if done.returncode == 0 else None


def committed_stamp(root: Path = _ROOT) -> str | None:
    """The revision HEAD's own `provenance.tex` carries, if it has one."""
    blob = _git_out(root, "show", f"HEAD:{_PROVENANCE_PATH}")
    match = _REV_LINE.search(blob or "")
    return match.group(1) if match else None


def content_revision(root: Path = _ROOT) -> str:
    """The commit the paper is built from: the newest one that changed anything but the stamp.

    Stamping HEAD cannot reach a fixed point, since committing the stamp makes a new HEAD, so
    every `make paper` left `provenance.tex` modified and `make release` refused the tree
    (D111). The newest commit that touched any path other than `provenance.tex` has the same
    tree as HEAD everywhere outside that file, and committing the stamp does not move it.

    The hash is cut to a fixed length: `git rev-parse --short` grows with the object count, so
    a shallow and a full clone could stamp different strings for the same commit. Where history
    is too shallow to tell whether the boundary commit changed only the stamp, the committed
    stamp is kept. Uncommitted changes to tracked files are marked, since no commit holds them.
    """
    others = (".", f":(exclude){_PROVENANCE_PATH}")
    rev = _git_out(root, "log", "-1", "--format=%H", "HEAD", "--", *others)
    if not rev:
        return ""
    if _git_out(root, "rev-parse", "--is-shallow-repository") == "true":
        git_dir = _git_out(root, "rev-parse", "--git-common-dir") or ".git"
        shallow = root / git_dir / "shallow"
        if shallow.is_file() and rev in shallow.read_text().split():
            kept = committed_stamp(root)
            if kept and re.fullmatch(r"[0-9a-f]{7,40}", kept):
                return kept
    stamp = rev[:_REV_LENGTH]
    if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", *others], cwd=root).returncode:
        stamp += "+uncommitted"
    return stamp


def check_stamp(root: Path = _ROOT) -> int:
    """0 when HEAD's `provenance.tex` names the commit `make paper` would stamp now, so that
    building the paper leaves the tree as committed. Compares; never rewrites."""
    have, want = committed_stamp(root), content_revision(root)
    if have and have == want:
        print(f"paper stamp: {have} is the content commit; `make paper` leaves the tree clean")
        return 0
    print(
        f"paper stamp: {_PROVENANCE_PATH} at HEAD says {have or 'nothing'}, the content commit is "
        f"{want or 'unknown'}.\nRun `make paper-tables` on a clean tree and commit "
        f"{_PROVENANCE_PATH} alone, in its own commit (never amend).",
        file=sys.stderr,
    )
    return 1


def _provenance(d: dict[str, Any], root: Path = _ROOT) -> str:
    rev = content_revision(root)
    digest = d["card"]["content_digest"].replace("sha256:", "")[:16]
    return (
        f"\\newcommand{{\\vernierGitRev}}{{{rev}}}\n"
        f"\\newcommand{{\\vernierCardDigest}}{{{digest}}}\n"
        f"\\newcommand{{\\vernierNPrimary}}{{{d['wave4']['n_primary']}}}\n"
        f"\\newcommand{{\\vernierNClaims}}{{{len(d['card']['claims'])}}}\n"
        f"\\newcommand{{\\vernierVerdict}}{{{_tex_escape(d['card']['verdict'])}}}\n"
    )


# ── appendices ──────────────────────────────────────────────────────────────────────────────


def _fmt_fixed(x: float, places: int) -> str:
    """Fixed-point rounding that does not depend on sub-ulp float noise.

    Rounds to 12 significant digits first so a value that is an exact tie in
    decimal (e.g. 13/16 = 0.8125) rounds the same way on every platform, then
    applies round-half-even.
    """
    q = Decimal(1).scaleb(-places)
    return str(Decimal(repr(round(x, 12))).quantize(q, rounding=ROUND_HALF_EVEN))


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs)


def _var(xs: list[float]) -> float:
    """Sample variance, matching numpy's ddof=1 as `estimation/ppi.py` uses it."""
    m = _mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)


def _confusion_per_corpus(d: dict[str, Any]) -> str:
    """Appendix B: per-corpus confusion matrices for both judges (n=153)."""
    frames = _read_committed(_FRAMES)
    labelled = [f for f in frames if f.get("r")]
    rows = []
    for corpus in ("egocentric-10k", "epic-kitchens-100", "ego4d"):
        arm = [f for f in labelled if f["corpus"] == corpus]
        for judge, key in (("gemini-2.5-flash", "g"), ("Qwen3-VL", "q")):
            hands = [[0, 0, 0] for _ in range(3)]
            manip = [[0, 0], [0, 0]]
            for f in arm:
                hands[f[key]["h"]][f["r"]["h"]] += 1
                manip[int(f[key]["m"])][int(f["r"]["m"])] += 1
            flat = " & ".join(str(hands[j][r]) for j in range(3) for r in range(3))
            rows.append(
                f"{_CORPUS_LABEL[corpus]} & {judge} & {len(arm)} & {flat} & "
                f"{manip[0][0]} & {manip[0][1]} & {manip[1][0]} & {manip[1][1]} \\\\"
            )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}llr rrrrrrrrr rrrr@{}}\n\\toprule\n"
        "& & & \\multicolumn{9}{c}{hand count, judge row $\\times$ rater column} "
        "& \\multicolumn{4}{c}{manipulation} \\\\\n"
        "\\cmidrule(lr){4-12}\\cmidrule(lr){13-16}\n"
        "corpus & judge & $n$ & 00 & 01 & 02 & 10 & 11 & 12 & 20 & 21 & 22 "
        "& FF & FT & TF & TT \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _ppi_variance(d: dict[str, Any]) -> str:
    """Appendix C: PPI++ variance decomposition for both open-judge and vendor full-arm pools."""
    frames = _read_committed(_FRAMES)
    stored = _read_committed(_STORED_LABELS)
    arm_ids: dict[str, set[str]] = {}
    for corpus, sample in (
        ("egocentric-10k", "E10k-ego"),
        ("epic-kitchens-100", "E10k-epic"),
        ("ego4d", "E10k-ego4d"),
    ):
        arm_ids[corpus] = {
            r["frame_id"] for r in _read_committed(_DATA / "membership" / f"{sample}.json")
        }

    rows: list[str] = []
    for arm_label, use_vendor in (("vendor ($N=9{,}800$)", True), ("open ($N\\approx 140$)", False)):
        if rows:
            rows.append("\\midrule")
        for corpus in ("egocentric-10k", "epic-kitchens-100", "ego4d"):
            pool = [f for f in frames if f["corpus"] == corpus]
            gold = [f for f in pool if f.get("r")]
            unl_open = [f for f in pool if not f.get("r")]
            unl_vendor = [r for r in stored if r["frame_id"] in arm_ids[corpus]]
            for task, key, skey in (("hand_count", "h", "hands_visible"), ("manipulation", "m", "manipulation")):
                def ind(v: Any, _t: str = task) -> float:
                    return float(v >= 1) if _t == "hand_count" else float(bool(v))

                y = [ind(f["r"][key]) for f in gold]
                jkey = "g" if use_vendor else "q"
                fg = [ind(f[jkey][key]) for f in gold]
                fu = (
                    [ind(r[skey]) for r in unl_vendor]
                    if use_vendor
                    else [ind(f["q"][key]) for f in unl_open]
                )
                n, big_n = len(y), len(fu)
                vfg = _var(fg)
                mfg, my = _mean(fg), _mean(y)
                cov = sum((a - mfg) * (b - my) for a, b in zip(fg, y)) / (n - 1)
                lam = min(1.0, max(0.0, cov / vfg)) if vfg > 0 else 0.0
                resid = [b - lam * a for a, b in zip(fg, y)]
                gold_term = _var(resid) / n
                unl_term = (lam**2) * _var(fu) / big_n
                share = 100 * gold_term / (gold_term + unl_term)
                rows.append(
                    f"{arm_label} & {_CORPUS_LABEL[corpus]} & {_TASK_LABEL[task]} & {n} & {big_n:,} & "
                    f"{_fmt_fixed(lam, 3)} & {gold_term:.2e} & {unl_term:.2e} & {share:.1f} \\\\"
                )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}lllrrrrrr@{}}\n\\toprule\n"
        "arm & corpus & task & $n$ & $N$ & $\\lambda$ & gold var & unl.\\ var & gold \\% \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _cluster_detail(d: dict[str, Any]) -> str:
    """Appendix D: exact unequal-cluster ANOVA ICC and Kish m_tilde for workers and factories."""
    rc = d["posthoc"]["raw_corpus_clustering"]
    rows: list[str] = []
    for level_label, c_key, a_key, d_key in (
        ("worker", "worker_clusters", "worker_anova", "worker_deff"),
        ("factory", "factory_clusters", "factory_anova", "factory_deff"),
    ):
        if rows:
            rows.append("\\midrule")
        for draw in ("S10k-U", "S10k-S"):
            c = rc[draw][c_key]
            tasks = rc[draw]["tasks"]
            deffs = [tasks[t][d_key] for t in ("hand_ge1", "hand_eq2", "active_manipulation")]
            iccs = [tasks[t][a_key]["icc"] for t in ("hand_ge1", "hand_eq2", "active_manipulation")]
            an = tasks["hand_ge1"][a_key]
            rows.append(
                f"{draw} ({level_label}) & {c['n_clusters']} & {c['mean_cluster_size']:.2f} & "
                f"{an['m_tilde']:.2f} & {c['min_cluster_size']}--{c['max_cluster_size']} & "
                f"{min(deffs):.2f}--{max(deffs):.2f} & {min(iccs):.3f}--{max(iccs):.3f} \\\\"
            )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}lrrrlrr@{}}\n\\toprule\n"
        "draw (level) & clusters & $\\bar{m}$ & $\\tilde{m}$ & min--max & deff range & ANOVA $\\hat{\\rho}$ \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _fig_forest(d: dict[str, Any]) -> str:
    """Active-manipulation prevalence: published point (no CI), open-judge PPI++, vendor full-arm PPI++."""
    vprev = d["margin"]["vendor_full_arm"]["prevalence"]
    rows: list[str] = []
    pub, open_ppi, vendor_ppi = [], [], []
    y = 0
    labels = []
    for arm, corpus_key, label in (
        ("G200-ego", "egocentric-10k", "Egocentric-10K"),
        ("G200-epic", "epic-kitchens-100", "EPIC-KITCHENS-100"),
        ("G200-ego4d", "ego4d", "Ego4D"),
    ):
        block = d["wave4"]["ppi"][arm]["manipulation"]
        vblock = vprev[corpus_key]["manipulation"]
        y += 1
        labels.append(f"{y}/{label}")
        pub.append(f"({block['published']},{y})")
        p_ = block["ppi"]
        half_open = (p_["ci"]["hi"] - p_["ci"]["lo"]) / 2
        open_ppi.append(f"({p_['value']},{y - 0.14:.2f}) +- ({half_open},0)")
        half_vend = (vblock["ci"]["hi"] - vblock["ci"]["lo"]) / 2
        vendor_ppi.append(f"({vblock['value']},{y + 0.14:.2f}) +- ({half_vend},0)")
    rows.append("\\begin{tikzpicture}")
    yticks = ",".join(lbl.split("/")[1] for lbl in labels)
    opts = (
        "width=0.78\\linewidth,height=5.4cm,xlabel={active manipulation prevalence},"
        "xmin=0.30,xmax=1.00,ytick={1,2,3},yticklabels={" + yticks + "},"
        "ymin=0.4,ymax=3.6,y dir=reverse,legend cell align=left,"
        # Above the axis, one entry per row: inside the axis the legend sat on the Ego4D row.
        "legend style={at={(0.5,1.03)},anchor=south,legend columns=1,"
        "font=\\footnotesize,draw=none,fill=none},grid=major,"
        "major grid style={dotted,gray!40},tick label style={font=\\footnotesize},"
        "label style={font=\\footnotesize}"
    )
    rows.append("\\begin{axis}[" + opts + "]")
    rows.append(
        "\\addplot+[only marks,mark=|,mark size=6pt,black,very thick] coordinates {"
        + " ".join(pub)
        + "};"
    )
    rows.append("\\addlegendentry{published (no interval)}")
    rows.append(
        "\\addplot+[only marks,mark=*,black,error bars/.cd,x dir=both,x explicit] coordinates {"
        + " ".join(vendor_ppi)
        + "};"
    )
    rows.append("\\addlegendentry{vendor stored arm ($N=9{,}800$), PPI++ 95\\% iid CI}")
    rows.append(
        "\\addplot+[only marks,mark=o,gray!80!black,error bars/.cd,x dir=both,x explicit] coordinates {"
        + " ".join(open_ppi)
        + "};"
    )
    rows.append("\\addlegendentry{open judge ($N\\approx 140$), PPI++ 95\\% iid CI}")
    rows.append("\\end{axis}")
    rows.append("\\end{tikzpicture}")
    return "\n".join(rows) + "\n"


def _sensitivity(d: dict[str, Any]) -> str:
    """Batch and labelling-pace sensitivity for both judges (first 93, all 153, >2s)."""
    judges = d["posthoc"]["error_direction_both_judges"]["judges"]
    rows: list[str] = []
    for jkey, jlabel in (("gemini-2.5-flash", "gemini-2.5-flash"), ("qwen3-vl", "Qwen3-VL")):
        if rows:
            rows.append("\\midrule")
        sens = judges[jkey]["sensitivity"]
        for skey, slabel in (
            ("first_batch_93", "first batch"),
            ("all_153", "all labels"),
            ("excluding_le_2s", "excl.\\ $\\leq$2\\,s"),
        ):
            b = sens[skey]
            g, m = b["hand_ge1"], b["manipulation"]
            rows.append(
                f"{jlabel} & {slabel} & {b['n']} & "
                f"{g['over']}/{g['at_risk_over']} & {g['under']}/{g['at_risk_under']} & "
                f"{m['over']}/{m['at_risk_over']} & {m['under']}/{m['at_risk_under']} \\\\"
            )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}llrrrrr@{}}\n\\toprule\n"
        "& & & \\multicolumn{2}{c}{$\\geq$1 hand} & \\multicolumn{2}{c}{manipulation} \\\\\n"
        "\\cmidrule(lr){4-5}\\cmidrule(lr){6-7}\n"
        "judge & subset & $n$ & over & under & over & under \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _fmt_p_plain(p: float) -> str:
    """A p-value that is not small: three decimals, four below 0.01."""
    return f"{p:.3f}" if p >= 0.01 else f"{p:.4f}"


def _net_overcall(d: dict[str, Any]) -> str:
    """Paired net over-calling per judge and scope: discordant counts, net bias, exact McNemar p (D103)."""
    judges = d["net"]["judges"]
    rows: list[str] = []
    for jkey, jlabel in (("gemini-2.5-flash", "gemini-2.5-flash"), ("qwen3-vl", "Qwen3-VL")):
        if rows:
            rows.append("\\midrule")
        j = judges[jkey]
        scopes = (
            ("pooled", j["overall"]),
            ("Egocentric-10K", j["per_corpus"]["egocentric-10k"]),
            ("EPIC-KITCHENS-100", j["per_corpus"]["epic-kitchens-100"]),
            ("Ego4D", j["per_corpus"]["ego4d"]),
            ("first batch", j["sensitivity"]["first_batch_93"]),
            ("second batch", j["sensitivity"]["second_batch_60"]),
            ("excl.\\ $\\leq$2\\,s", j["sensitivity"]["excluding_le_2s"]),
        )
        for slabel, block in scopes:
            cells = ""
            for task in ("hand_ge1", "manipulation"):
                c = block[task]
                cells += (
                    f" & {c['over']}:{c['under']} & {_signed(c['net_bias_pp'], 1)} & "
                    f"{_fmt_p_plain(c['mcnemar_exact_p'])}"
                )
            rows.append(f"{jlabel} & {slabel} & {block['hand_ge1']['n']}{cells} \\\\")
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}llr rrr rrr@{}}\n\\toprule\n"
        "& & & \\multicolumn{3}{c}{$\\geq$1 hand} & \\multicolumn{3}{c}{manipulation} \\\\\n"
        "\\cmidrule(lr){4-6}\\cmidrule(lr){7-9}\n"
        "judge & scope & $n$ & over:under & net (pp) & $p$ & over:under & net (pp) & $p$ \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _net_macros(net: Any) -> str:
    """The paired net-over-call figures the prose quotes (D103)."""
    g, q = net["judges"]["gemini-2.5-flash"], net["judges"]["qwen3-vl"]
    ego = g["per_corpus"]["egocentric-10k"]
    second_g = g["sensitivity"]["second_batch_60"]["manipulation"]
    second_q = q["sensitivity"]["second_batch_60"]["manipulation"]
    per_corpus_p = [
        cell["mcnemar_exact_p"]
        for judge in (g, q)
        for scope in judge["per_corpus"].values()
        for cell in scope.values()
    ]
    out = _macro("NetAlpha", f"{net['alpha']:.2f}")
    out += _macro("NetGemHandP", f"{g['overall']['hand_ge1']['mcnemar_exact_p']:.4f}")
    out += _macro("NetGemHandPp", _signed(g["overall"]["hand_ge1"]["net_bias_pp"]))
    out += _macro("NetGemManipOver", g["overall"]["manipulation"]["over"])
    out += _macro("NetGemManipUnder", g["overall"]["manipulation"]["under"])
    out += _macro("NetGemManipN", g["overall"]["manipulation"]["n"])
    out += _macro("NetGemManipPp", _signed(g["overall"]["manipulation"]["net_bias_pp"]))
    out += _macro("NetGemManipP", f"{g['overall']['manipulation']['mcnemar_exact_p']:.2f}")
    out += _macro("NetQwenHandP", f"{q['overall']['hand_ge1']['mcnemar_exact_p']:.3f}")
    out += _macro("NetQwenManipP", f"{q['overall']['manipulation']['mcnemar_exact_p']:.3f}")
    out += _macro("NetGemEgoHandOver", ego["hand_ge1"]["over"])
    out += _macro("NetGemEgoHandUnder", ego["hand_ge1"]["under"])
    out += _macro("NetGemEgoHandP", f"{ego['hand_ge1']['mcnemar_exact_p']:.2f}")
    out += _macro("NetGemEgoManipOver", ego["manipulation"]["over"])
    out += _macro("NetGemEgoManipUnder", ego["manipulation"]["under"])
    out += _macro("NetGemEgoManipP", f"{ego['manipulation']['mcnemar_exact_p']:.3f}")
    out += _macro("NetMinCorpusP", f"{min(per_corpus_p):.3f}")
    out += _macro("NetGemFirstManipP", f"{g['sensitivity']['first_batch_93']['manipulation']['mcnemar_exact_p']:.3f}")
    out += _macro("NetGemSecondManipOver", second_g["over"])
    out += _macro("NetGemSecondManipUnder", second_g["under"])
    out += _macro("NetQwenSecondManipOver", second_q["over"])
    out += _macro("NetQwenSecondManipUnder", second_q["under"])
    return out



_COV_ARMS = (("vendor_full_arm", "vendor"), ("open_judge_gold_pool", "open"))
_COV_CORPORA = (("egocentric-10k", "Egocentric-10K"), ("epic-kitchens-100", "EPIC-KITCHENS-100"), ("ego4d", "Ego4D"))
_COV_TASKS = (("hand_count", "$\\geq$1 hand"), ("manipulation", "manipulation"))
_COV_MARGINS = (
    ("egocentric-10k_minus_epic-kitchens-100", "lead over EPIC"),
    ("egocentric-10k_minus_ego4d", "lead over Ego4D"),
)


def _ppi_coverage(d: dict[str, Any]) -> str:
    """Simulated coverage of the nominal 95% PPI++ intervals at the gold sizes held (D113)."""
    cov = d["cov"]

    def scen(cell: dict[str, Any]) -> str:
        return " & ".join(
            f"{cell['scenarios'][s]['coverage'] * 100:.1f}" for s in ("plug_in", "jeffreys", "upper_bound", "lower_bound")
        )

    rows: list[str] = []
    for akey, alabel in _COV_ARMS:
        if rows:
            rows.append("\\midrule")
        for ckey, clabel in _COV_CORPORA:
            for tkey, tlabel in _COV_TASKS:
                c = cov["prevalence"][akey][ckey][tkey]
                ci = c["observed"]["normal_ci"]
                rows.append(
                    f"{alabel} & {clabel}, {tlabel} & {c['n_gold']} & {scen(c)} & "
                    f"{c['min_coverage_student_t'] * 100:.1f} & "
                    f"$[{ci['lo'] * 100:.1f}, {ci['hi'] * 100:.1f}]$ & --- \\\\"
                )
        for mkey, mlabel in _COV_MARGINS:
            for tkey, tlabel in _COV_TASKS:
                c = cov["margins"][akey][mkey][tkey]
                ci, cal = c["normal"]["ci_pp"], c["calibrated"]
                wide = "---" if cal["critical_value"] is None else (
                    f"$[{_signed(cal['ci_pp']['lo'], 1)}, {_signed(cal['ci_pp']['hi'], 1)}]$"
                )
                rows.append(
                    f"{alabel} & {mlabel}, {tlabel} & --- & {scen(c)} & "
                    f"{c['min_coverage_student_t'] * 100:.1f} & "
                    f"$[{_signed(ci['lo'], 1)}, {_signed(ci['hi'], 1)}]$ & {wide} \\\\"
                )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}llr rrrr r ll@{}}\n\\toprule\n"
        "& & & \\multicolumn{4}{c}{coverage of the printed interval (\\%)} & & & \\\\\n"
        "\\cmidrule(lr){4-7}\n"
        "arm & interval & $n$ & plug-in & Jeffreys & upper & lower & $t$, min & printed & tuned \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _rev_macros(rev: Any) -> str:
    """The paired readings under the rater's own review labels, and their tipping points (D142).

    The paper's sentences that the open judge clears the level on both tasks hold on the primary
    labels only; these are the figures that say so. Every one is a field of the artifact."""
    q, g = rev["judges"]["qwen3-vl"], rev["judges"]["gemini-2.5-flash"]
    sub = q["review_substituted"]["overall"]["manipulation"]["review_substituted"]
    out = _macro("RevNReviewed", rev["review_pass"]["n_reviewed"])
    out += _macro("RevNDisagreement", rev["review_pass"]["n_by_arm"]["disagreement"])
    out += _macro("RevQwenManipReversed", q["tipping"]["manipulation"]["review_reach"]["overcall_frames_reversed_by_review"])
    out += _macro("RevQwenManipOver", sub["over"])
    out += _macro("RevQwenManipUnder", sub["under"])
    out += _macro("RevQwenManipP", f"{sub['mcnemar_exact_p']:.3f}")
    out += _macro("RevQwenHandTip", q["tipping"]["hand_ge1"]["primary"]["mcnemar_min_overcall_reversals_to_lose_alpha"])
    out += _macro("RevQwenManipTip", q["tipping"]["manipulation"]["primary"]["mcnemar_min_overcall_reversals_to_lose_alpha"])
    out += _macro("RevGemHandTip", g["tipping"]["hand_ge1"]["primary"]["mcnemar_min_overcall_reversals_to_lose_alpha"])
    return out


def _dep_macros(dep: Any) -> str:
    """How far the two judges are two readings (D158): shared over-call frames, the exact test of
    independence given the rater's label and the corpus, the registered unit's statistic, and
    judge-judge agreement. Every one is a field of the artifact."""
    out = ""
    for task, name in (("hand_ge1", "Hand"), ("manipulation", "Manip")):
        block = dep["error_dependence"][task]
        frames = block["overcall_frames"]
        test = block["stratified_by_corpus"]["overcalls_given_rater_negative_and_corpus"]
        out += _macro(f"Dep{name}Vendor", frames["vendor"])
        out += _macro(f"Dep{name}Open", frames["open"])
        out += _macro(f"Dep{name}Shared", frames["shared"])
        out += _macro(f"Dep{name}Distinct", frames["distinct"])
        out += _macro(f"Dep{name}Expected", f"{test['shared_expected_if_independent']:.2f}")
        out += _macro(f"Dep{name}P", f"{test['p_one_sided_at_least_observed']:.3f}")
    manip = dep["error_dependence"]["manipulation"]
    out += _macro("DepManipUnderShared", manip["undercalls_given_rater_positive"]["both_judges_wrong"])
    out += _macro("DepManipPhi", f"{manip['all_errors']['phi']:.3f}")
    out += _macro("DepManipSharedReviewed", manip["review_by_overcall_cell"]["both_judges"]["reviewed"])
    out += _macro("DepManipSharedReversed", manip["review_by_overcall_cell"]["both_judges"]["reversed_by_review"])
    pools = dep["judge_judge_agreement"]["gold_pools"]
    out += _macro("DepPoolN", pools["n"])
    out += _macro("DepAcOneHand", f"{pools['hand_ge1']['ac1']:.3f}")
    out += _macro("DepAcOneManip", f"{pools['manipulation']['ac1']:.3f}")
    # D162: the hostile reading of the same file. Multiplicity, how far each task's count is from
    # the other verdict, the odds-ratio intervals, the review labels, and the two PPI arms.
    audit = dep["audit"]
    s = audit["summary"]
    quoted = s["test_the_paper_quotes"]
    out += _macro("DepNTests", dep["summary"]["n_exact_tests"])
    out += _macro("DepManipHolmP", f"{s['quoted_manipulation_test_holm_p']:.3f}")
    out += _macro("DepHolmSurvivors", s["n_tests_below_alpha_after_holm"])
    out += _macro("DepHandShort", s["quoted_hand_test_shared_frames_short_of_rejecting"])
    out += _macro("DepManipSlack", s["quoted_manipulation_test_shared_frames_above_not_rejecting"])
    for task, name in (("hand_ge1", "Hand"), ("manipulation", "Manip")):
        ci = audit["overcall_odds_ratio"][task][quoted]["ci95"]
        out += _macro(f"Dep{name}OrLo", f"{ci['lo']:.2f}")
        out += _macro(f"Dep{name}OrHi", f"{ci['hi']:.1f}")
    out += _macro("DepManipReviewP", f"{s['quoted_manipulation_test_p_under_review_labels']:.3f}")
    arms = audit["ppi_arm_dependence"]["summary"]
    out += _macro("DepPpiPrevCorrMin", f"{arms['prevalence_correlation_min']:.2f}")
    out += _macro("DepPpiPrevCorrMax", f"{arms['prevalence_correlation_max']:.2f}")
    out += _macro("DepPpiMarginCorrMin", f"{arms['margin_correlation_min']:.2f}")
    out += _macro("DepPpiMarginCorrMax", f"{arms['margin_correlation_max']:.2f}")
    out += _macro("DepPpiNPrev", arms["n_prevalence_cells"])
    out += _macro("DepPpiNMargins", arms["n_margins"])
    # D171: Holm's verdict on the quoted test under every family the tests' names define.
    fam = dep["holm_family_sensitivity"]
    out += _macro("DepNDistinct", fam["n_distinct_tests"])
    out += _macro("DepFamN", fam["summary"]["n_families_with_a_correction"])
    out += _macro("DepFamRejects", fam["summary"]["n_families_in_which_the_quoted_manipulation_test_is_below_alpha"])
    out += _macro("DepFamPMin", f"{fam['summary']['quoted_manipulation_test_holm_p_min']:.3f}")
    out += _macro("DepFamPMax", f"{fam['summary']['quoted_manipulation_test_holm_p_max']:.3f}")
    # D181: the same families with the tests read two-sided, and the gold frames against the
    # unlabelled frames each gold-corrected estimate sets them beside.
    side = dep["sidedness_sensitivity"]["summary"]
    out += _macro("DepTwoSidedRawMin", f"{side['quoted_manipulation_test_two_sided_raw_p_min']:.3f}")
    out += _macro("DepTwoSidedRawMax", f"{side['quoted_manipulation_test_two_sided_raw_p_max']:.3f}")
    by_side = side["by_side"]
    out += _macro(
        "DepPointFamRejects",
        by_side["point_probability"]["n_families_with_a_correction_in_which_it_is_below_alpha"],
    )
    out += _macro(
        "DepDoubledFamRejects", by_side["doubled"]["n_families_with_a_correction_in_which_it_is_below_alpha"]
    )
    gold = dep["gold_selection_check"]["summary"]
    out += _macro("GoldSelN", gold["n_tests"])
    out += _macro("GoldSelMinP", f"{gold['min_raw_p']:.2f}")
    out += _macro("GoldSelNMin", gold["n_gold_min"])
    out += _macro("GoldSelNMax", gold["n_gold_max"])
    out += _macro("GoldSelMaxDiff", f"{gold['max_abs_gold_minus_unlabelled_pp']:.1f}")
    # D192: what that check could have seen, and the three corpora taken together.
    power = dep["gold_selection_power"]["summary"]
    out += _macro("GoldPowDetectMin", f"{power['smallest_detectable_abs_difference_pp_min']:.1f}")
    out += _macro("GoldPowDetectMax", f"{power['smallest_detectable_abs_difference_pp_max']:.1f}")
    # D195: the cells in which no gold rate above the unlabelled one could have been separated.
    out += _macro("GoldPowNoHigher", power["n_cells_in_which_no_higher_gold_rate_is_below_alpha"])
    out += _macro("GoldPowPooledN", power["n_pooled_tests"])
    out += _macro("GoldPowPooledNGold", power["pooled_n_gold_min"])
    out += _macro("GoldPowPooledMinP", f"{power['pooled_min_p_point_probability']:.2f}")
    return out


def _deff_interval_macros(posthoc: Any) -> str:
    """D171: jackknife intervals on the linearised design effects, as counts of cells and the
    extreme limits. Every one is a field of `data/cluster_posthoc.json`."""
    s = posthoc["design_effect_interval"]["summary"]
    out = _macro("DeffNCells", s["n_cells"])
    out += _macro("DeffWorkerAboveOne", s["n_worker_cells_with_interval_above_one"])
    out += _macro("DeffWorkerBelow", s["n_worker_cells_with_interval_below_threshold"])
    out += _macro("DeffWorkerLoMin", f"{s['worker_ci95_lo_min']:.2f}")
    out += _macro("DeffWorkerHiMax", f"{s['worker_ci95_hi_max']:.2f}")
    out += _macro("DeffLinMaxDiff", f"{s['worker_max_abs_linearised_minus_registered']:.2f}")
    out += _macro("DeffFactoryAboveOne", s["n_factory_cells_with_interval_above_one"])
    out += _macro("DeffFactoryAboveThreshold", s["n_factory_cells_with_interval_above_threshold"])
    out += _macro("DeffFactoryAboveWorker", s["n_cells_with_factory_interval_above_worker_interval"])
    out += _macro("DeffFactoryLoMin", f"{s['factory_ci95_lo_min']:.2f}")
    return out


def _deff_coverage_macros(djc: Any) -> str:
    """D182: simulated coverage of D171's jackknife intervals and the paper's counts under the
    alternative intervals. Every one is a field of `data/deff_jackknife_coverage_posthoc.json`."""
    s = djc["summary"]
    out = _macro("DjcReplicates", f"{djc['replicates']:,}".replace(",", "{,}"))
    out += _macro("DjcNPopulations", s["n_populations"])
    for level, name in (("worker", "Worker"), ("factory", "Factory")):
        normal = s["coverage"][level]["normal"]
        boot = normal["by_population"]["cluster_bootstrap"]
        # The heavy-tailed family is printed per truth (D191): the lowest coverage over all
        # populations belongs to one of the two and the paper says which, so no macro prints
        # the minimum over populations without naming the population it is from.
        for truth, tag in (("observed", "Obs"), ("threshold", "Thr")):
            heavy = normal["by_population"][f"all_or_nothing_{truth}"]
            out += _macro(f"Djc{name}Heavy{tag}CovMin", f"{heavy['coverage_min'] * 100:.1f}")
        out += _macro(f"Djc{name}BootCovMin", f"{boot['coverage_min'] * 100:.1f}")
        out += _macro(f"Djc{name}BootCovMax", f"{boot['coverage_max'] * 100:.1f}")
        out += _macro(f"Djc{name}AboveMax", f"{normal['rate_wholly_above_truth_max'] * 100:.1f}")
    alt = s["alternatives"]
    out += _macro("DjcNAlt", s["n_alternative_intervals"])
    out += _macro("DjcAltWorkerAboveOneMin", alt["fewest_worker_cells_with_interval_above_one"])
    out += _macro("DjcAltAllBelow", alt["n_alternatives_with_every_worker_cell_below_threshold"])
    out += _macro("DjcAltWorkerBelowMin", alt["fewest_worker_cells_with_interval_below_threshold"])
    out += _macro("DjcAltWorkerHiMax", f"{alt['worker_hi_max']:.2f}")
    out += _macro("DjcAltFactoryAboveThresholdMin", alt["fewest_factory_cells_with_interval_above_threshold"])
    out += _macro("DjcAltFactoryAboveThresholdMax", alt["most_factory_cells_with_interval_above_threshold"])
    return out


def _cov_macros(cov: Any) -> str:
    """The interval-coverage figures the prose quotes (D113, extended by D119)."""
    s = cov["summary"]
    three = s["d113_three_populations"]
    ego4d = cov["margins"]["vendor_full_arm"]["egocentric-10k_minus_ego4d"]
    ego_hand = cov["prevalence"]["vendor_full_arm"]["egocentric-10k"]["hand_count"]
    ego_manip = cov["prevalence"]["vendor_full_arm"]["egocentric-10k"]["manipulation"]
    exact = cov["gold_only_exact"]["comparisons"]["egocentric-10k_minus_ego4d"]
    dep = cov["dependence"]["by_scenario"]["plug_in"]
    out = _macro("CovReplicates", f"{cov['replicates']:,}".replace(",", "{,}"))
    out += _macro("CovPrevMin", f"{s['prevalence_min_coverage'] * 100:.1f}")
    out += _macro("CovPrevMax", f"{s['prevalence_max_coverage'] * 100:.1f}")
    out += _macro("CovPrevMinT", f"{s['prevalence_min_coverage_student_t'] * 100:.1f}")
    out += _macro("CovPrevMinThree", f"{three['prevalence_min_coverage'] * 100:.1f}")
    out += _macro("CovMarginMin", f"{s['margin_min_coverage'] * 100:.1f}")
    out += _macro("CovMarginMax", f"{s['margin_max_coverage'] * 100:.1f}")
    out += _macro("CovMarginMinT", f"{s['margin_min_coverage_student_t'] * 100:.1f}")
    out += _macro("CovMarginMinThree", f"{three['margin_min_coverage'] * 100:.1f}")
    out += _macro("CovMissAbove", f"{s['prevalence_max_one_sided_miss_above_truth'] * 100:.1f}")
    out += _macro("CovMissBelow", f"{s['prevalence_max_one_sided_miss_below_truth'] * 100:.1f}")
    out += _macro("CovEgoHandMin", f"{ego_hand['min_coverage'] * 100:.1f}")
    out += _macro("CovEgoManipMin", f"{ego_manip['min_coverage'] * 100:.1f}")
    out += _macro("CovWiden", f"{s['margin_max_widening_factor']:.2f}")
    out += _macro("CovWidenThree", f"{three['margin_max_widening_factor']:.2f}")
    out += _macro("CovThreeCalLower", f"{three['calibrated_min_coverage_in_lower_bound'] * 100:.1f}")
    out += _macro("CovMarginCells", s["n_margin_cells"])
    out += _macro("CovReadingsChanged", s["n_margin_readings_changed_calibrated"])
    out += _macro("CovEgoFourDHandDist", f"{ego4d['hand_count']['distance_from_zero_in_se']:.2f}")
    out += _macro("CovEgoFourDHandCrit", f"{ego4d['hand_count']['calibrated']['critical_value']:.2f}")
    out += _macro("CovExactHandP", f"{exact['hand_count']['holm_adjusted_p']:.3f}")
    out += _macro("CovExactManipP", f"{exact['manipulation']['holm_adjusted_p']:.3f}")
    out += _macro("CovExactTests", s["gold_only_exact_n_tests"])
    out += _macro("CovDepMarginDrop", f"{dep['margin_max_coverage_drop'] * 100:.1f}")
    out += _macro("CovDepPrevDrop", f"{dep['prevalence_max_coverage_drop'] * 100:.1f}")
    out += _macro("CovDepMin", f"{s['dependence_min_coverage'] * 100:.1f}")
    return out


# ── optional blocks: resolve by name or fail by name ────────────────────────────────────────

Path_ = tuple[str, ...]


def _opt(block: Any, *paths: Path_) -> Any:
    """First of `paths` that resolves inside `block`, else None. Never invents a value."""
    for path in paths:
        cur = block
        for key in path:
            if not isinstance(cur, dict) or key not in cur:
                break
            cur = cur[key]
        else:
            return cur
    return None


def _need(block: Any, what: str, *paths: Path_) -> Any:
    """`_opt`, but a miss is an error naming the field and every path that was tried."""
    got = _opt(block, *paths)
    if got is None:
        tried = ", ".join("/".join(path) for path in paths)
        raise KeyError(f"{what}: none of [{tried}] resolves; fix the path here, do not type the number")
    return got


def _signed(x: float, places: int = 2) -> str:
    """A signed figure that prints correctly in text and in math mode alike.

    Table cells use it too: a bare `-1.32` in text mode sets a hyphen, not a minus sign."""
    body = f"{abs(x):.{places}f}"
    return f"\\ensuremath{{-}}{body}" if x < 0 else f"+{body}"


def _macro(name: str, value: object) -> str:
    if not name.isalpha():
        raise ValueError(f"TeX macro names are letters only: {name!r}")
    return f"\\newcommand{{\\vernier{name}}}{{{value}}}\n"


_AC1 = (("ac1",), ("gwet_ac1",))
_AC1_LO = (("ac1_ci", "lo"), ("ci", "lo"), ("ac1_ci_lo",))
_AC1_HI = (("ac1_ci", "hi"), ("ci", "hi"), ("ac1_ci_hi",))
_KAPPA = (("kappa",), ("cohen_kappa",))
_RAW = (("raw_agreement",), ("raw",), ("agreement",))
_N = (("n",), ("n_frames",), ("n_matched",), ("n_pairs",))
# The three codings of PREREG-V2 (and of the vendor agreement block), with accepted spellings.
_CODINGS: tuple[tuple[str, str, str, tuple[Path_, ...]], ...] = (
    ("Hand", "hand count, ternary", "ternary",
     (("hand_count_ternary",), ("hand_count",), ("ternary",), ("hands_ternary",))),
    ("GeOne", "$\\geq$1 hand", "$\\geq$1 hand",
     (("hand_ge1",), ("hand_count_ge1",), ("ge1_hand",), ("hand_ge1_binary",))),
    ("Manip", "active manipulation", "manipulation",
     (("manipulation",), ("active_manipulation",))),
)


def _agreement_macros(prefix: str, block: Any, what: str) -> str:
    """AC1, its interval, kappa and raw agreement for each coding found under `block`."""
    out = ""
    for suffix, _long, _short, paths in _CODINGS:
        stat = _need(block, f"{what} {suffix}", *paths)
        out += _macro(f"{prefix}{suffix}AcOne", f"{_need(stat, f'{what} {suffix} ac1', *_AC1):.3f}")
        out += _macro(f"{prefix}{suffix}AcOneLo", f"{_need(stat, f'{what} {suffix} ac1 lo', *_AC1_LO):.3f}")
        out += _macro(f"{prefix}{suffix}AcOneHi", f"{_need(stat, f'{what} {suffix} ac1 hi', *_AC1_HI):.3f}")
        out += _macro(f"{prefix}{suffix}Kappa", f"{_need(stat, f'{what} {suffix} kappa', *_KAPPA):.3f}")
        out += _macro(f"{prefix}{suffix}Raw", f"{_need(stat, f'{what} {suffix} raw', *_RAW):.3f}")
    return out


def _rate_pct(arm: Any, what: str) -> float:
    """An error rate in percent, from a fraction or from an explicit percent field."""
    pct = _opt(arm, ("error_rate_pct",), ("rate_pct",))
    if pct is not None:
        return float(pct)
    return 100 * float(_need(arm, what, ("error_rate",), ("rate",)))


def _vendor_macros(v: Any) -> str:
    """Vendor (`gemini-2.5-flash`) agreement and H5, from `wave4_analysis.json`."""
    what = "wave4 vendor_agreement_and_h5"
    agreement = _opt(v, ("agreement",), ("H4",), ("ac1_kappa",))
    out = _agreement_macros("Vendor", agreement if agreement is not None else v, what)
    h5 = _need(v, f"{what} H5", ("H5",), ("h5",), ("h5_manipulation_error",), ("manipulation_error_by_corpus",))
    for suffix, paths in (
        ("Ego", (("egocentric",), ("G200-ego",), ("egocentric-10k",), ("ego",))),
        ("Epic", (("epic_kitchens",), ("G200-epic",), ("epic-kitchens-100",), ("epic",))),
    ):
        arm = _need(h5, f"{what} H5 {suffix}", *paths)
        out += _macro(f"Vendor{suffix}Err", f"{_rate_pct(arm, f'{what} H5 {suffix} rate'):.2f}")
        out += _macro(f"Vendor{suffix}N", _need(arm, f"{what} H5 {suffix} n", *_N))
        errors = _opt(arm, ("errors",), ("n_errors",), ("n_error",), ("k",))
        if errors is not None:
            out += _macro(f"Vendor{suffix}ErrCount", errors)
    gap = _need(h5, f"{what} H5 gap", ("diff_pp",), ("delta_pp",), ("gap_pp",))
    out += _macro("VendorHfiveGap", _signed(float(gap)))
    lo = _opt(h5, ("diff_ci_pp", "lo"), ("delta_ci_pp", "lo"), ("ci_pp", "lo"), ("newcombe_ci_pp", "lo"))
    hi = _opt(h5, ("diff_ci_pp", "hi"), ("delta_ci_pp", "hi"), ("ci_pp", "hi"), ("newcombe_ci_pp", "hi"))
    if lo is not None and hi is not None:
        out += _macro("VendorHfiveGapLo", _signed(float(lo)))
        out += _macro("VendorHfiveGapHi", _signed(float(hi)))
    holds = _opt(h5, ("holds",))
    if holds is not None:
        out += _macro("VendorHfiveHolds", "holds" if holds else "fails")
    return out


def _hsix_baseline_macros(b: Any) -> str:
    """RED-TEAM A8 for H6: the probe against the constant majority-class answer.

    Two references, as `scripts/h6_a8_audit.py` writes them: the stored vendor labels the
    probe was trained to imitate (the holdout its fidelity is measured on) and the human gold
    evaluation half. The constant baseline is always there. The probe's own chance-corrected
    figures exist only when its per-frame predictions were reproduced; when they were not,
    those macros are not defined, so a sentence citing one fails to compile instead of
    printing a number nobody computed.
    """
    what = "wave4 h6_a8_baseline"
    out = ""
    for prefix, paths in (
        ("Hsix", (("teacher_fidelity_holdout",), ("fidelity",))),
        ("HsixGold", (("human_gold_eval_split",), ("human_gold",))),
    ):
        ref = _need(b, f"{what} {prefix}", *paths)
        coding = _need(ref, f"{what} {prefix} ternary coding", ("hand_count_ternary",), ("hand_count",))
        const = _need(coding, f"{what} {prefix} constant baseline", ("constant_baseline",), ("majority_baseline",))
        out += _macro(f"{prefix}Majority", f"{_need(const, f'{what} {prefix} majority', *_RAW, ('accuracy',)):.4f}")
        out += _macro(f"{prefix}N", _need(coding, f"{what} {prefix} n", *_N))
        cls = _opt(const, ("always_answers",))
        if cls is not None and prefix == "Hsix":
            out += _macro("HsixMajorityClass", cls)
        # Probe figures: present together or not at all.
        if _opt(coding, *_AC1) is not None:
            if prefix != "Hsix":
                out += _macro(f"{prefix}Raw", f"{_need(coding, f'{what} {prefix} raw', *_RAW):.4f}")
            out += _macro(f"{prefix}AcOne", f"{_need(coding, f'{what} {prefix} ac1', *_AC1):.3f}")
            out += _macro(f"{prefix}Kappa", f"{_need(coding, f'{what} {prefix} kappa', *_KAPPA):.3f}")
            margin = _opt(coding, ("raw_agreement_minus_constant_baseline",))
            if margin is not None:
                out += _macro(f"{prefix}OverMajority", _signed(100 * float(margin)))
    return out


def _m1_sizing_macros(d: dict[str, Any]) -> str:
    """The comparative margin, its intervals, and what each variance model says it would cost."""
    sens = d["posthoc"]["evaluation_cluster_sensitivity"]
    m = sens["arms"]["vendor_full_arm"]["egocentric_minus_epic_margin"]["manipulation"]
    out = _macro("MarginManip", _signed(m["corrected_margin_pp"]))
    out += _macro("MarginManipPublished", _signed(m["published_margin_pp"]))
    out += _macro("MarginManipIidLo", _signed(m["iid_ci_pp"]["lo"]))
    out += _macro("MarginManipIidHi", _signed(m["iid_ci_pp"]["hi"]))
    out += _macro("EpicParticipants", sens["epic_participants_K"])
    needed: list[int] = []
    iid = m["iid_gold_per_arm"]
    if iid["achievable_by_labelling_alone"]:
        out += _macro("IidGold", iid["gold_per_arm"])
        needed.append(int(iid["gold_per_arm"]))
    for entry in m["model1_epic_k37_grid"]:
        suffix = _M1_SUFFIX[entry["scenario"]]
        sz = entry["gold_per_arm_to_exclude_published"]
        places = 3 if entry["scenario"] == "matched_ego_anova" else 2
        out += _macro(f"MOneRho{suffix}", f"{entry['rho_epic']:.{places}f}")
        out += _macro(f"MOneCiLo{suffix}", _signed(entry["margin_ci_pp"]["lo"]))
        out += _macro(f"MOneCiHi{suffix}", _signed(entry["margin_ci_pp"]["hi"]))
        out += _macro(f"MOneFloor{suffix}", f"{_m1_floor_pp(entry):.2f}")
        out += _macro(f"MOneUnlFloor{suffix}", f"{sz['floor_half_width_pp']:.2f}")
        if sz["achievable_by_labelling_alone"]:
            out += _macro(f"MOneGold{suffix}", sz["gold_per_arm"])
            needed.append(int(sz["gold_per_arm"]))
        else:
            out += _macro(f"MOneGold{suffix}", "unachievable")
    m2 = m["model2_direct_deff"]
    sz2 = m2["gold_per_arm_to_exclude_published"]
    out += _macro("MTwoDeff", f"{m2['deff_multiplier']:.3f}")
    out += _macro("MTwoCiLo", _signed(m2["ci_pp"]["lo"]))
    out += _macro("MTwoCiHi", _signed(m2["ci_pp"]["hi"]))
    if sz2["achievable_by_labelling_alone"]:
        out += _macro("MTwoGold", sz2["gold_per_arm"])
        needed.append(int(sz2["gold_per_arm"]))
    # Additional labels beyond the gold each arm already holds, across every achievable model.
    prev = d["margin"]["vendor_full_arm"]["prevalence"]
    have = [prev[c]["manipulation"]["n_gold"] for c in ("egocentric-10k", "epic-kitchens-100")]
    if needed:
        per_arm = [max(0, n - h) for n in (min(needed), max(needed)) for h in have]
        totals = [sum(max(0, n - h) for h in have) for n in (min(needed), max(needed))]
        out += _macro("GoldPerArmLo", min(needed))
        out += _macro("GoldPerArmHi", max(needed))
        out += _macro("ExtraGoldPerArmLo", min(per_arm))
        out += _macro("ExtraGoldPerArmHi", max(per_arm))
        out += _macro("ExtraGoldTotalLo", totals[0])
        out += _macro("ExtraGoldTotalHi", totals[1])
    return out


def _macros(d: dict[str, Any]) -> str:
    """Every prose figure that is not provenance, as a macro. Byte-stable across commits."""
    w, r1 = d["wave4"], d["rung1"]
    out = "% Generated by scripts/export_paper_tables.py. Do not edit; rerun `make paper-tables`.\n"
    out += _m1_sizing_macros(d)
    out += _macro("HsixFidelity", f"{r1['fidelity_vs_gemini_2_5_flash']:.4f}")
    out += _macro("HsixNTrain", r1["n_train"])
    out += _macro("HsixNCal", r1["n_calibration_gold"])
    out += _macro("HsixNEval", r1["n_eval_gold"])
    out += _macro("HsixNGold", r1["n_calibration_gold"] + r1["n_eval_gold"])
    hand_ece = _opt(w, ("H7_calibration", "hand_count", "ece"))
    if hand_ece is not None:
        out += _macro("HsevenHandEce", f"{hand_ece:.4f}")
    if "h6_a8_baseline" in w:
        out += _hsix_baseline_macros(w["h6_a8_baseline"])
    if "vendor_agreement_and_h5" in w:
        out += _vendor_macros(w["vendor_agreement_and_h5"])
    out += _net_macros(d["net"])
    out += _rev_macros(d["rev"])
    out += _dep_macros(d["dep"])
    out += _deff_interval_macros(d["posthoc"])
    out += _deff_coverage_macros(d["djc"])
    out += _cov_macros(d["cov"])
    if d.get("r2") is not None:
        out += _r2_macros(d["r2"])
    return out


# ── figures (numbers only; no frame is ever embedded) ───────────────────────────────────────


def _num(x: float) -> str:
    """A plot coordinate, rounded the same way on every platform."""
    return _fmt_fixed(float(x), 4)


_AXIS_STYLE = (
    "tick label style={font=\\footnotesize},label style={font=\\footnotesize},"
    "legend cell align=left,legend style={font=\\footnotesize,draw=none,fill=none},"
    "major grid style={dotted,gray!40}"
)


def _fig_error_direction(d: dict[str, Any]) -> str:
    """Over-call against under-call, both judges, both binary tasks, with Wilson intervals.

    One row per judge and task. The dark bar is the rate at which the judge says yes where the
    rater says no; the open bar is the reverse. The fraction beside each bar is the count.
    """
    judges = d["posthoc"]["error_direction_both_judges"]["judges"]
    n = d["posthoc"]["error_direction_both_judges"]["n_primary"]
    labels: list[str] = []
    series: dict[str, list[str]] = {"over": [], "under": []}
    notes: list[str] = []
    top = 0.0
    shift = {"over": "3.6pt", "under": "-3.6pt"}
    y = 0
    for jkey, jlabel in (("gemini-2.5-flash", "gemini-2.5-flash"), ("qwen3-vl", "Qwen3-VL")):
        for tkey, tlabel in (("hand_ge1", "$\\geq$1 hand"), ("manipulation", "manipulation")):
            y += 1
            labels.append(f"{jlabel}\\\\{tlabel}")
            b = judges[jkey]["overall"][tkey]
            for side in ("over", "under"):
                wil = b[f"{side}_wilson"]
                rate, lo, hi = wil["rate_pct"], wil["lo_pct"], wil["hi_pct"]
                top = max(top, hi)
                series[side].append(f"({_num(rate)},{y}) += ({_num(hi - rate)},0) -= ({_num(rate - lo)},0)")
                notes.append(
                    f"\\node[anchor=west,font=\\scriptsize,yshift={shift[side]}] at "
                    f"(axis cs:{_num(hi)},{y}) {{{b[side]}/{b[f'at_risk_{side}']}}};"
                )
    xmax = 10 * math.ceil((top + 9) / 10)
    opts = (
        "xbar,width=0.74\\linewidth,height=7.0cm,bar width=5.2pt,"
        f"xmin=0,xmax={xmax},ymin=0.45,ymax={y}.55,y dir=reverse,"
        f"xlabel={{error rate against single-rater gold (\\%, $n={n}$)}},"
        f"ytick={{{','.join(str(k) for k in range(1, y + 1))}}},"
        f"yticklabels={{{','.join(labels)}}},yticklabel style={{align=right}},"
        "ytick style={draw=none},xmajorgrids,axis line style={gray},"
        "legend style={at={(0.5,1.03)},anchor=south,legend columns=2,column sep=6pt},"
        "area legend," + _AXIS_STYLE
    )
    bar = "error bars/.cd,x dir=both,x explicit,error bar style={black,line width=0.6pt}"
    rows = [
        "\\begin{tikzpicture}",
        "\\begin{axis}[" + opts + "]",
        f"\\addplot+[xbar,bar shift={shift['over']},draw=black,fill=black!55,mark=none,{bar}] coordinates {{"
        + " ".join(series["over"]) + "};",
        "\\addlegendentry{over-call (judge yes, rater no)}",
        f"\\addplot+[xbar,bar shift={shift['under']},draw=black,fill=white,mark=none,{bar}] coordinates {{"
        + " ".join(series["under"]) + "};",
        "\\addlegendentry{under-call (judge no, rater yes)}",
        *notes,
        "\\end{axis}",
        "\\end{tikzpicture}",
    ]
    return "\n".join(rows) + "\n"


def _fig_design_effect(d: dict[str, Any]) -> str:
    """Design effect by clustering level, per draw and task, against the iid reference of 1.

    The file carries a point design effect per level and no interval on it, so the bars carry
    none either. The dotted line is the pre-registered H2 bar, read from the H2 result file.
    """
    rc = d["posthoc"]["raw_corpus_clustering"]
    thresholds = {d["h2u"]["h2_threshold"], d["h2s"]["h2_threshold"]}
    if len(thresholds) != 1:
        raise ValueError(f"the two H2 result files disagree on the threshold: {sorted(thresholds)}")
    h2_bar = thresholds.pop()
    labels: list[str] = []
    worker: list[str] = []
    factory: list[str] = []
    top = float(h2_bar)
    x = 0
    for draw in ("S10k-U", "S10k-S"):
        for task, name in (
            ("hand_ge1", "$\\geq$1 hand"),
            ("hand_eq2", "2 hands"),
            ("active_manipulation", "manipulation"),
        ):
            x += 1
            t = rc[draw]["tasks"][task]
            labels.append(f"{draw}\\\\{name}")
            worker.append(f"({x},{_num(t['worker_deff'])})")
            factory.append(f"({x},{_num(t['factory_deff'])})")
            top = max(top, t["worker_deff"], t["factory_deff"])
    ymax = math.ceil(top + 0.6)
    left, right = "0.4", f"{x}.6"
    near = (
        "nodes near coords,nodes near coords style={black,font=\\scriptsize,fill=white,inner sep=1pt,yshift=1.5pt,"
        "/pgf/number format/.cd,fixed,fixed zerofill,precision=2}"
    )
    opts = (
        "ybar,width=0.92\\linewidth,height=6.4cm,bar width=9pt,"
        f"xmin={left},xmax={right},ymin=0,ymax={ymax},"
        "ylabel={design effect (variance ratio to iid)},"
        f"xtick={{{','.join(str(k) for k in range(1, x + 1))}}},"
        f"xticklabels={{{','.join(labels)}}},xticklabel style={{align=center}},"
        "xtick style={draw=none},ymajorgrids,axis line style={gray},"
        "legend style={at={(0.5,1.03)},anchor=south,legend columns=2,column sep=6pt},"
        + _AXIS_STYLE
    )
    rows = [
        "\\begin{tikzpicture}",
        "\\begin{axis}[" + opts + "]",
        # Reference rules first, so the value labels sit on top of them.
        f"\\draw[black,dashed,line width=0.7pt] (axis cs:{left},1) -- (axis cs:{right},1);",
        f"\\draw[black,densely dotted,line width=0.7pt] (axis cs:{left},{_num(h2_bar)}) -- "
        f"(axis cs:{right},{_num(h2_bar)});",
        f"\\addplot+[ybar,area legend,draw=black,fill=white,mark=none,{near}] coordinates {{"
        + " ".join(worker) + "};",
        "\\addlegendentry{clustered by worker}",
        f"\\addplot+[ybar,area legend,draw=black,fill=black!55,mark=none,{near}] coordinates {{"
        + " ".join(factory) + "};",
        "\\addlegendentry{clustered by factory}",
        "\\addlegendimage{line legend,black,dashed,line width=0.7pt}",
        "\\addlegendentry{iid reference (deff $=1$)}",
        "\\addlegendimage{line legend,black,densely dotted,line width=0.7pt}",
        f"\\addlegendentry{{pre-registered H2 bar (deff $={h2_bar:g}$)}}",
        "\\end{axis}",
        "\\end{tikzpicture}",
    ]
    return "\n".join(rows) + "\n"


def _fig_margin_cluster(d: dict[str, Any]) -> str:
    """The manipulation margin against EPIC under each variance assumption, as a forest.

    Same point estimate on every row; only the interval widens. The solid rule is no lead, the
    dashed rule is the published lead.
    """
    sens = d["posthoc"]["evaluation_cluster_sensitivity"]
    m = sens["arms"]["vendor_full_arm"]["egocentric_minus_epic_margin"]["manipulation"]
    point, published = m["corrected_margin_pp"], m["published_margin_pp"]
    k_epic = sens["epic_participants_K"]
    intervals: list[tuple[str, float, float]] = [
        ("registered iid PPI++", m["iid_ci_pp"]["lo"], m["iid_ci_pp"]["hi"])
    ]
    for entry in m["model1_epic_k37_grid"]:
        intervals.append(
            (f"M1 ($K{{=}}{k_epic}$) {_m1_rho_tex(entry)}", entry["margin_ci_pp"]["lo"], entry["margin_ci_pp"]["hi"])
        )
    m2 = m["model2_direct_deff"]
    intervals.append(
        (f"M2 worker-level deff $={m2['deff_multiplier']:.3f}$", m2["ci_pp"]["lo"], m2["ci_pp"]["hi"])
    )
    coords = " ".join(
        f"({_num(point)},{y}) += ({_num(hi - point)},0) -= ({_num(point - lo)},0)"
        for y, (_label, lo, hi) in enumerate(intervals, 1)
    )
    n_rows = len(intervals)
    xmin = 2 * math.floor((min(lo for _l, lo, _h in intervals) - 1) / 2)
    xmax = 2 * math.ceil((max(max(hi for _l, _lo, hi in intervals), published) + 4) / 2)
    opts = (
        "width=0.70\\linewidth,height=5.6cm,clip=false,"
        f"xmin={xmin},xmax={xmax},ymin=0.4,ymax={n_rows}.6,y dir=reverse,"
        "xlabel={Egocentric-10K minus EPIC-KITCHENS-100, active manipulation (pp)},"
        f"ytick={{{','.join(str(k) for k in range(1, n_rows + 1))}}},"
        f"yticklabels={{{','.join(label for label, _lo, _hi in intervals)}}},"
        "ytick style={draw=none},xmajorgrids,axis line style={gray}," + _AXIS_STYLE
    )
    rows = [
        "\\begin{tikzpicture}",
        "\\begin{axis}[" + opts + "]",
        f"\\draw[black,line width=0.6pt] (axis cs:0,0.4) -- (axis cs:0,{n_rows}.6);",
        f"\\draw[black,dashed,line width=0.7pt] (axis cs:{_num(published)},0.4) -- "
        f"(axis cs:{_num(published)},{n_rows}.6);",
        "\\node[anchor=south west,font=\\scriptsize,inner sep=2pt] at (axis cs:0,0.4) {no lead};",
        f"\\node[anchor=south west,font=\\scriptsize,inner sep=2pt] at (axis cs:{_num(published)},0.4) "
        f"{{published ${published:+.2f}$\\,pp}};",
        "\\addplot+[only marks,mark=*,mark size=2.2pt,black,mark options={fill=black},"
        "error bars/.cd,x dir=both,x explicit,error bar style={black,line width=0.8pt},"
        "error mark options={black,rotate=90,mark size=3pt}] coordinates {" + coords + "};",
        f"\\node[anchor=south east,font=\\scriptsize,inner sep=2pt] at (axis cs:{_num(point)},0.4) "
        f"{{corrected ${point:+.2f}$\\,pp}};",
        "\\end{axis}",
        "\\end{tikzpicture}",
    ]
    return "\n".join(rows) + "\n"


# ── second rater (PREREG-V2); emitted only once data/inter_rater_v2.json exists ─────────────

_R2_INTER = (("R2_G1",), ("inter_rater",), ("inter_rater_agreement",), ("agreement",), ("R2-G1",), ("r2_g1",))
_R2_GATE = (
    ("R2_G1", "decidability_gate_passed"), ("decidability_gate_passed",), ("inter_rater", "decidability_gate_passed"),
    ("R2-G1", "decidability_gate_passed"), ("r2_g1", "decidability_gate_passed"),
)
_R2_SUBSET_LABEL = {
    "G200-ego": "Egocentric-10K", "G200-epic": "EPIC-KITCHENS-100", "G200-ego4d": "Ego4D",
    "egocentric-10k": "Egocentric-10K", "epic-kitchens-100": "EPIC-KITCHENS-100", "ego4d": "Ego4D",
}
_R2_JUDGES = (
    ("gemini-2.5-flash", "gemini-2.5-flash", (("gemini-2.5-flash",), ("gemini",), ("vendor",))),
    ("qwen3-vl", "Qwen3-VL", (("qwen3-vl",), ("Qwen3-VL",), ("qwen",), ("open",))),
)
_R2_GOLDS = (
    ("RTwo", "R2 alone", (("against_r2_alone",), ("r2_alone",), ("r2",))),
    ("ROne", "R1 alone", (("against_r1_alone",), ("r1_alone",), ("r1",))),
    ("Consensus", "consensus", (("against_consensus",), ("consensus",), ("r1_r2_consensus",))),
    ("Exact", "R1 = R2 only", (("exact_agreement_subset_descriptive",), ("exact_agreement_subset",))),
)


def _evaluated(block: Any) -> bool:
    """A block `scripts/inter_rater_v2.py` actually computed, not one it withheld with a reason."""
    return isinstance(block, dict) and block.get("status", "evaluated") == "evaluated"


def _r2_subsets(r2: Any) -> list[tuple[str, Any]]:
    """(label, block) for the overall comparison, each corpus, and each labelling batch."""
    inter = _need(r2, "inter_rater_v2 inter-rater block", *_R2_INTER)
    out: list[tuple[str, Any]] = [("all frames", _need(inter, "inter_rater_v2 overall", ("overall",), ("all",)))]
    per_corpus = _opt(inter, ("per_corpus",), ("by_corpus",), ("corpora",))
    for key, block in (per_corpus or {}).items():
        out.append((_R2_SUBSET_LABEL.get(key, key.replace("_", " ")), block))
    batches = _opt(inter, ("batches",), ("by_batch",), ("per_batch",))
    for key, block in (batches or {}).items():
        # `batches` also carries the batch difference and a note; only agreement tables are rows.
        if isinstance(block, dict) and all(
            isinstance(_opt(block, *paths), dict) for _s, _l, _sh, paths in _CODINGS
        ):
            out.append((key.replace("_", " "), block))
    # A subset with no frame in it says why and has no statistic to print.
    return [(label, block) for label, block in out if _opt(block, *_N) != 0]


def _subset_n(block: Any, what: str) -> int:
    """Matched frames in a subset: stated on the subset, or on its ternary coding."""
    n = _opt(block, *_N)
    if n is None:
        n = _need(_need(block, what, *_CODINGS[0][3]), what, *_N)
    return int(n)


def _r2_macros(r2: Any) -> str:
    inter = _need(r2, "inter_rater_v2 inter-rater block", *_R2_INTER)
    if not _evaluated(inter):
        return ""
    overall = _need(inter, "inter_rater_v2 overall", ("overall",), ("all",))
    out = _macro("RtwoN", _subset_n(overall, "inter_rater_v2 overall n"))
    out += _agreement_macros("Rtwo", overall, "inter_rater_v2 overall")
    gate = _need({"g": _opt(r2, *_R2_GATE)}, "inter_rater_v2 decidability_gate_passed", ("g",))
    out += _macro("RtwoGate", "passed" if gate else "failed")
    return out


def _inter_rater_v2(d: dict[str, Any]) -> str | None:
    """R1 against R2: AC1 with its interval, kappa and raw agreement, per subset and coding.

    None while R2-G1 is not evaluated (a rater has not finished the manifest)."""
    if not _evaluated(_need(d["r2"], "inter_rater_v2 inter-rater block", *_R2_INTER)):
        return None
    rows: list[str] = []
    for label, block in _r2_subsets(d["r2"]):
        if rows:
            rows.append("\\midrule")
        n = _subset_n(block, f"inter_rater_v2 {label} n")
        for _suffix, long_name, _short, paths in _CODINGS:
            what = f"inter_rater_v2 {label} {long_name}"
            stat = _need(block, what, *paths)
            rows.append(
                f"{label} & {n} & {long_name} & {_need(stat, what + ' ac1', *_AC1):.3f} & "
                f"[{_need(stat, what + ' ac1 lo', *_AC1_LO):.3f}, {_need(stat, what + ' ac1 hi', *_AC1_HI):.3f}] & "
                f"{_need(stat, what + ' kappa', *_KAPPA):.3f} & {_need(stat, what + ' raw', *_RAW):.3f} \\\\"
            )
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}lrlrlrr@{}}\n\\toprule\n"
        "subset & $n$ & coding & AC1 & 95\\% CI & $\\kappa$ & raw \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _error_direction_v2(d: dict[str, Any]) -> str | None:
    """Judge error direction against R2 alone and against the R1/R2 consensus subset."""
    block = _opt(d["r2"], ("R2_G2",), ("error_direction",), ("r2_g2",))
    if not _evaluated(block):
        return None
    rows: list[str] = []
    for _suffix, gold_label, gold_paths in _R2_GOLDS:
        gold = _opt(block, *gold_paths)
        if gold is None or not _evaluated(gold):
            continue
        if rows:
            rows.append("\\midrule")
        judges = _opt(gold, ("judges",)) or gold
        gold_label = f"{gold_label} ($n={_need(gold, 'inter_rater_v2 error direction n', *_N)}$)"
        for _jkey, jlabel, jpaths in _R2_JUDGES:
            what = f"inter_rater_v2 error direction, {gold_label}, {jlabel}"
            judge = _need(judges, what, *jpaths)
            judge = _opt(judge, ("overall",)) or judge
            for tkey, tlabel in (("hand_ge1", "$\\geq$1 hand"), ("manipulation", "active manipulation")):
                b = _need(judge, f"{what}, {tkey}", (tkey,))
                ow, uw = b["over_wilson"], b["under_wilson"]
                rows.append(
                    f"{gold_label} & {jlabel} & {tlabel} & {b['over']}/{b['at_risk_over']} & "
                    f"{ow['rate_pct']:.1f} [{ow['lo_pct']:.1f}, {ow['hi_pct']:.1f}] & "
                    f"{b['under']}/{b['at_risk_under']} & "
                    f"{uw['rate_pct']:.1f} [{uw['lo_pct']:.1f}, {uw['hi_pct']:.1f}] \\\\"
                )
    if not rows:
        raise KeyError("inter_rater_v2 R2_G2 is evaluated but no gold source (against_r2_alone, ...) resolves")
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}lllrlrl@{}}\n\\toprule\n"
        "gold & judge & task & over & rate (95\\% CI) & under & rate (95\\% CI) \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


def _ci_cell(block: Any, *paths: Path_) -> str:
    ci = _opt(block, *paths)
    if not isinstance(ci, dict) or "lo" not in ci or "hi" not in ci:
        return "---"
    return f"[{_signed(ci['lo'])}, {_signed(ci['hi'])}]"


def _registered_verdict(b: Any) -> str:
    """The PREREG-V2 sentence(s) the registered iid interval selects; none is registered for
    the secondary margin, which prints as a dash."""
    flags = _opt(b, ("verdict", "registered"))
    if not isinstance(flags, dict):
        return "---"
    held = [name.replace("_", " ") for name, on in flags.items() if on]
    return "; ".join(held) if held else "---"


def _margin_v2_confirmatory(d: dict[str, Any]) -> str | None:
    """The confirmatory margin (M-V2) per gold source and task, with its registered verdict.

    None when the extension frames have not been labelled, so the block is absent or says so.
    """
    conf = _opt(d["r2"], ("M_V2",), ("confirmatory",), ("m_v2",))
    if not _evaluated(conf):
        return None
    by_gold = _opt(conf, ("gold",), ("by_gold",)) or conf
    rows: list[str] = []
    for _suffix, gold_label, gold_paths in _R2_GOLDS:
        gold = _opt(by_gold, *(p for p in gold_paths if not p[0].startswith("against_")))
        if not _evaluated(gold):
            continue
        if rows:
            rows.append("\\midrule")
        tasks = _opt(gold, ("tasks",), ("margins",)) or gold
        for long_name, paths in (
            ("active manipulation", (("delta_manip",), ("manipulation",))),
            ("$\\geq$1 hand", (("delta_ge1h",), ("hand_ge1",), ("hand_count",))),
        ):
            what = f"inter_rater_v2 confirmatory, {gold_label}, {long_name}"
            b = _need(tasks, what, *paths)
            n_arm = _opt(b, ("n_gold",), ("n_gold_per_arm",)) or _opt(gold, ("n_gold",), ("n_gold_per_arm",))
            if isinstance(n_arm, dict):
                n_arm = "/".join(str(v) for v in n_arm.values())
            ivs = _need(b, what + " intervals", ("intervals_pp",))
            rows.append(
                f"{gold_label} & {long_name} & {n_arm if n_arm is not None else '---'} & "
                f"{_signed(_need(b, what + ' published margin', ('published_margin_pp',)))} & "
                f"{_signed(_need(b, what + ' corrected margin', ('delta_pp',), ('corrected_margin_pp',)))} & "
                f"{_ci_cell(ivs, ('iid_ppi',))} & "
                f"{_ci_cell(ivs, ('model1_matched_ego_anova',))} & "
                f"{_ci_cell(ivs, ('model2_direct_deff',))} & "
                f"{_registered_verdict(b)} \\\\"
            )
    if not rows:
        return None
    body = "\n".join(rows)
    return (
        "\\begin{tabular}{@{}llrrrllll@{}}\n\\toprule\n"
        "gold & task & $n$/arm & pub. & corr. & iid 95\\% CI & M1 ($\\hat{\\rho}_{\\text{ego}}$) & M2 & registered verdict \\\\\n"
        f"\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}\n"
    )


_R2_BUILDERS: dict[str, Callable[[dict[str, Any]], str | None]] = {
    "inter_rater_v2": _inter_rater_v2,
    "error_direction_v2": _error_direction_v2,
    "margin_v2_confirmatory": _margin_v2_confirmatory,
}


# ── provenance display: which result file is behind which table and figure ──────────────────


class _Recording(dict[str, Any]):
    """The loaded data, noting which top-level keys a builder reads."""

    def __init__(self, d: dict[str, Any]) -> None:
        super().__init__(d)
        self.used: set[str] = set()

    def __getitem__(self, key: str) -> Any:
        self.used.add(key)
        return super().__getitem__(key)

    def get(self, key: str, default: Any = None) -> Any:
        self.used.add(key)
        return super().get(key, default)


def _sources_read(builder: Callable[[dict[str, Any]], str | None], d: dict[str, Any]) -> list[Path]:
    """The committed files `builder` reads: those it takes from the loaded data, in the order
    of `_SOURCES`, then those it reads from disk. Observed by running the builder, not
    declared, so the list cannot fall behind the code."""
    global _disk_reads
    recording = _Recording(d)
    outer, _disk_reads = _disk_reads, []
    try:
        builder(recording)
        from_disk = _disk_reads
    finally:
        _disk_reads = outer
    paths = [_SOURCES[k] for k in _SOURCES if k in recording.used and d.get(k) is not None]
    return paths + [p for p in dict.fromkeys(from_disk) if p not in paths]


def _all_sources_read(d: dict[str, Any]) -> dict[str, list[Path]]:
    """generated stem -> files read, for every file the exporter writes from result files."""
    builders: dict[str, Callable[[dict[str, Any]], str | None]] = {**_BUILDERS}
    if d.get("r2") is not None:
        builders.update(_R2_BUILDERS)
    builders["provenance"] = _provenance
    return {stem: _sources_read(builder, d) for stem, builder in builders.items()}


_FLOAT = re.compile(r"\\begin\{(table|figure)\}.*?\\end\{\1\}", re.DOTALL)
_INPUT = re.compile(r"\\input\{generated/([A-Za-z0-9_]+)\}")
_LABEL = re.compile(r"\\label\{([^}]+)\}")
_FLOAT_NAME = {"table": "Table", "figure": "Figure"}


def _float_labels(paper_tex: str) -> dict[str, tuple[str, str]]:
    r"""generated stem -> (Table|Figure, label) for every float of the paper that `\input`s a
    generated file, in the order the floats appear. A float that inputs one without a
    `\label` fails here: the provenance table could not point at it."""
    found: dict[str, tuple[str, str]] = {}
    for match in _FLOAT.finditer(paper_tex):
        body = match.group(0)
        label = _LABEL.search(body)
        for stem in _INPUT.findall(body):
            if label is None:
                raise ValueError(f"paper/vernier.tex inputs generated/{stem} in a float with no \\label")
            found[stem] = (_FLOAT_NAME[match.group(1)], label.group(1))
    return found


def _tex_path(path: Path) -> str:
    """A repository path the `url` package may break at a slash or a dot."""
    return f"\\path{{{path.relative_to(_ROOT).as_posix()}}}"


def _artifact_sources(d: dict[str, Any]) -> str:
    """Appendix: every generated table and figure, where it is, and the result files it reads."""
    read = _all_sources_read(d)

    def files(stem: str) -> str:
        return ", ".join(_tex_path(p) for p in read[stem])

    rows = [
        f"{kind}~\\ref{{{label}}} & \\pageref{{{label}}} & \\path{{{stem}.tex}} & {files(stem)} \\\\"
        for stem, (kind, label) in _float_labels(d["paper_tex"]).items()
        if stem not in _PROVENANCE_BUILDERS
    ]
    rows.append(f"figures in running text & --- & \\path{{macros.tex}} & {files('macros')} \\\\")
    rows.append(f"build stamp (page footer) & --- & \\path{{provenance.tex}} & {files('provenance')} \\\\")
    return (
        "\\begin{tabular}{@{}lrl>{\\raggedright\\arraybackslash}p{0.42\\linewidth}@{}}\n"
        "\\toprule\n"
        "item & page & generated file & committed files read \\\\\n"
        "\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\n\\end{tabular}\n"
    )


def _source_digests(d: dict[str, Any]) -> str:
    """Appendix: size and SHA-256 of every file a generated file reads, as it sits on disk."""
    readers: dict[Path, int] = {}
    for paths in _all_sources_read(d).values():
        for path in paths:
            readers[path] = readers.get(path, 0) + 1
    rows = []
    for path, n_readers in readers.items():
        if not path.exists():  # a result supplied in memory, as the tests do for R2
            continue
        size, sha = _digest(path)
        rows.append(
            f"{_tex_path(path)} & " + f"{size:,}".replace(",", "{,}")
            + f" & \\texttt{{{sha[:16]}}} & {n_readers} \\\\"
        )
    return (
        "\\begin{tabular}{@{}lrlr@{}}\n\\toprule\n"
        "committed file & bytes & SHA-256 (first 16 hex digits) & read by \\\\\n"
        "\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\n\\end{tabular}\n"
    )


_BUILDERS: dict[str, Callable[[dict[str, Any]], str]] = {
    "replication": _replication,
    "error_direction": _error_direction,
    "disagreement_tags": _disagreement_tags,
    "prevalence": _prevalence,
    "margins": _margins,
    "design_effect": _design_effect,
    "cluster_sensitivity": _cluster_sensitivity,
    "ledger": _ledger,
    "confusion_per_corpus": _confusion_per_corpus,
    "ppi_variance": _ppi_variance,
    "cluster_detail": _cluster_detail,
    "fig_forest": _fig_forest,
    "fig_error_direction": _fig_error_direction,
    "fig_design_effect": _fig_design_effect,
    "fig_margin_cluster": _fig_margin_cluster,
    "vendor_prevalence": _vendor_prevalence,
    "sensitivity": _sensitivity,
    "net_overcall": _net_overcall,
    "ppi_coverage": _ppi_coverage,
    "macros": _macros,
}
# Built last: each runs the builders above to see what they read.
_PROVENANCE_BUILDERS: dict[str, Callable[[dict[str, Any]], str]] = {
    "artifact_sources": _artifact_sources,
    "source_digests": _source_digests,
}


def build_all(d: dict[str, Any]) -> dict[str, str]:
    """Every generated file except `provenance.tex`, by stem. Pure: same data, same bytes."""
    files = {name: builder(d) for name, builder in _BUILDERS.items()}
    if d.get("r2") is not None:
        for name, r2_builder in _R2_BUILDERS.items():
            tex = r2_builder(d)
            if tex is not None:
                files[name] = tex
    files.update({name: builder(d) for name, builder in _PROVENANCE_BUILDERS.items()})
    return files


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out", type=Path, default=_OUT,
        help="directory to write into (default: paper/generated); use a scratch directory to preview",
    )
    parser.add_argument(
        "--check-stamp", action="store_true",
        help="write nothing; fail unless the committed provenance.tex already names the content commit",
    )
    args = parser.parse_args(argv)
    if args.check_stamp:
        return check_stamp()
    out: Path = args.out
    d = _load()
    out.mkdir(parents=True, exist_ok=True)
    files = build_all(d)
    for name, tex in files.items():
        (out / f"{name}.tex").write_text(tex)
    (out / "provenance.tex").write_text(_provenance(d))
    # Remove retired run_ledger.tex if present so paper/generated/ holds only active tables.
    # An R2 table whose block is not in the data is likewise not left behind from an older run.
    for stale in ("run_ledger", *(n for n in _R2_BUILDERS if n not in files)):
        retired = out / f"{stale}.tex"
        if retired.exists():
            retired.unlink()
    shown = out.relative_to(_ROOT) if out.is_relative_to(_ROOT) else out
    print(f"wrote {len(files) + 1} files to {shown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
