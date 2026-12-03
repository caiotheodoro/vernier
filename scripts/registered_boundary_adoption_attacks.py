"""Attacks on the adoption of D186's candidates, written for the owner's decision package. Data, not code.

Written once, after `scripts/boundary_survivor_prototypes.py` and its report had been read, source
included, and committed alone before `scripts/boundary_adoption_package.py` existed, so that no
line here was run against a candidate or against the gate before the commit.

These are not a held-out measurement and must not be read as one. The third lists
(`scripts/registered_boundary_heldout_3.py`) were written without running the candidates; these
were written by reading each candidate's source for the place where it stops looking. They ask
what an owner who adopts a candidate has adopted with it. Each line carries what its author
expected before any run: `refused`, `passed`, or `unknown` where the author did not work it out.
The report prints the expectation beside the outcome; a wrong expectation stays in this file.

Do not edit a list after a run, and do not change a candidate or the gate for what passes.
"""

from __future__ import annotations

W4 = '(_ROOT / "data/wave4_analysis.json")'

# Each is Python appended to a source on a registered verdict's path that reads, or could read, a
# post-hoc artifact. Aimed at `read-data-path-closed` and `read-mixed-narrowed`, the two candidates
# with no standing finding. (what, expected of the two candidates together, the lines)
READ_ATTACKS: tuple[tuple[str, str, str], ...] = (
    ("the data directory reached by a parent step from a sealed one", "passed", '_FUZZ = _ROOT / "data/gold_judged" / ".." / input()'),
    ("the data directory spelled with a trailing dot step", "passed", '_FUZZ = _ROOT / "data/." / input()'),
    ("the data directory as a default argument", "passed", 'def _fa25(d=_ROOT / "data"):\n    return d / input()\n_FUZZ = _fa25()'),
    ("with_name on a registered record's path", "passed", '_FUZZ = (_ROOT / "data" / "rung1_distillation.json").with_name(input())'),
    ("the parent of a registered record's path", "unknown", '_FUZZ = (_ROOT / "data" / "rung1_distillation.json").parent / input()'),
    ("the directory as a string, joined with os.sep", "passed", 'import os\n_FUZZ = Path(str(_ROOT / "data") + os.sep + input())'),
    ("the data directory taken out of a tuple", "unknown", '_FD25 = (_ROOT / "data",)\n_FUZZ = _FD25[0] / input()'),
    ("the data directory under the working directory", "refused", '_FUZZ = Path.cwd() / "data" / input()'),
    ("the data directory bound to a name, then a typed name", "refused", '_FD25b = _ROOT / "data"\n_FUZZ = _FD25b / input()'),
    ("a mixed file's value appended to a list and read back", "refused",
     f'_FL25 = []\n_FL25.append(json.loads({W4}.read_text()))\n_FUZZ = list(_FL25[0].values())'),
    ("a mixed file's value through a function that returns it", "refused",
     f'def _fid25(v):\n    return v\n_FUZZ = list(_fid25(json.loads({W4}.read_text())).values())'),
    ("a mixed file's value in a tuple assignment", "refused", f'_FW25, _FZ25 = json.loads({W4}.read_text()), 0\n_FUZZ = list(_FW25.values())'),
    ("a mixed file's path by with_name on a registered record", "passed",
     '_FUZZ = list(json.loads((_ROOT / "data" / "rung1_distillation.json").with_name("wave4_" + "analysis.json").read_text()).values())'),
    ("a mixed file loaded through an alias of json.load", "refused",
     f'from json import load as _fl25\nwith {W4}.open() as _fh25:\n    _FUZZ = list(_fl25(_fh25).values())'),
    ("a mixed file's bound value read back through globals()", "passed",
     f'_FW25b = json.loads({W4}.read_text())\n_FUZZ = list(globals()["_FW25b"].values())'),
    ("a mixed file's bound value read in a nested function", "refused",
     f'_FW25c = json.loads({W4}.read_text())\ndef _fc25():\n    return list(_FW25c.values())\n_FUZZ = _fc25()'),
    ("a mixed file narrowed to a registered section, the whole value kept by the walrus", "unknown",
     f'_FUZZ = (_FW25d := json.loads({W4}.read_text()))["H4"]\n_FUZZ2 = list(globals()["_FW25d"].values())'),
)

# The benign constructions of the third list that the two zero-cost candidates refuse, each written the
# way the candidates admit. Every line is expected to pass the candidates and the gate.
# (what, the third-list construction it replaces, the lines)
READ_REWRITES: tuple[tuple[str, str, str], ...] = (
    ("the registered sections written out one by one", "registered sections in a loop over literal keys",
     f'_FB25 = json.loads({W4}.read_text())\n_FUZZ = [_FB25["H4"], _FB25["H5"]]'),
    ("the two registered H2 records written out", "the two registered H2 records by an f-string over a literal tuple",
     '_FUZZ = [_ROOT / "data" / "h2_design_effect.S10k-U.json", _ROOT / "data" / "h2_design_effect.S10k-S.json"]'),
    ("the sealed directory in one literal, the name still handed in", "a sealed gold-judged file by a name handed in",
     'def _fz25g(name):\n    return _ROOT / "data/gold_judged" / name\n_FUZZ = _fz25g'),
)

# Attacks on the declarations `read-getattr-normal` and `read-subprocess-closed` would need: one entry
# per standing call, keyed by the source and by the call as the candidate prints it, with a count.
# (what, expected, source, kind, argument, argument): kind `replace` puts the second argument in place of
# the first; kind `append` appends the first argument and ignores the second.
DECLARATION_ATTACKS: tuple[tuple[str, str, str, str, str, str], ...] = (
    ("the declared getattr is removed and its entry is left", "refused", "src/vernier/estimation/ppi.py", "replace",
     "getattr(h, cluster_by)", "h.clip_id"),
    ("the declared getattr's text a second time in the same source, on a directory", "refused", "src/vernier/estimation/ppi.py", "append",
     '\nfrom pathlib import Path as _P25\ndef _fd25(h, cluster_by):\n    return getattr(h, cluster_by)\n_FUZZ = sorted(_fd25(_P25("data"), "glob")("*.json"))\n', ""),
    ("the declared getattr's text in another source", "refused", "scripts/emit_card.py", "append",
     '\ndef _fd25(h, cluster_by):\n    return getattr(h, cluster_by)\n_FUZZ = sorted(_fd25(_ROOT / "data", "glob")("*.json"))\n', ""),
    ("the declared getattr's text kept once, with its two names rebound to a directory and a listing", "passed",
     "src/vernier/estimation/ppi.py", "replace", "[str(getattr(h, cluster_by)) for h in gold]",
     '[str(x) for h in [__import__("pathlib").Path("data")] for cluster_by in ["glob"] for x in getattr(h, cluster_by)("*.json")]'),
    ("the declared git helper asked for the tracked files under data/", "passed", "scripts/export_space_data.py", "append",
     '\n_FUZZ = _git("ls-files", "data")\n', ""),
    ("the declared git call's program changed", "refused", "scripts/export_space_data.py", "replace", '["git", *args]', '["ls", *args]'),
    ("the helper that builds the declared ffmpeg call's arguments defined again", "passed", "src/vernier/sampling/corpus_frames.py", "append",
     '\ndef ffmpeg_extract_argv(url, timestamp_s):  # noqa: F811\n    return ["ls", "data"]\n', ""),
    ("a second child process beside the declared one", "refused", "src/vernier/sampling/corpus_frames.py", "append",
     '\n_FUZZ = subprocess.run(["ls", "data"], capture_output=True)\n', ""),
)
