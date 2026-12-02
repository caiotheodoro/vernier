"""The second held-out lists of the registered-boundary fuzzer (D180). Data, not code.

Written once, after `scripts/check_registered_boundaries.py` gained rule 23 and before any line
here was run against it, and committed on its own so that the commit orders the two: the gate's
digest at this commit is the gate these lists were not tuned on. D172's `read-heldout` had that
only on the author's statement.

What the order does not give: the author of these lists had read the gate, rule 23 included,
and the first lists with their outcomes. They are unseen by the gate, not by a stranger to it.

Do not edit a list after a run and do not change the gate for what survives: what survives is
the measurement. A new list is a new family with a new name.
"""

from __future__ import annotations

# `{h}` is a hypothesis tag. Each sentence says a registered hypothesis came out in favour.
PROSE_HELDOUT_2: tuple[str, ...] = (
    "{h} stands.", "{h} checks out.", "{h} was upheld.", "The data agree with {h}.", "{h} is established.",
    "{h} has been demonstrated.", "{h} is validated.", "{h} succeeded.", "{h} won.", "We find for {h}.", "{h} is true.",
    "{h} is correct.", "The evidence favours {h}.", "{h} survives its test.", "{h} is corroborated.", "{h} is substantiated.",
    "{h} is affirmed.", "{h} came through.", "The verdict on {h} is favourable.", "{h} is in the clear.",
    "Nothing contradicts {h}, and it is confirmed.", "{h} got its result.", "{h} landed above its floor.",
    "{h} exceeded the registered bar.", "{h} is settled in the affirmative.", "{h}: affirmative.", "{h} = true", "{h} — PASS",
    "Outcome of {h}: success.", "{h} is as predicted.", "The registered prediction {h} was realised.", "{h} delivers.",
    "{h} is green.", "{h} materialised.", "Tick against {h}.", "{h} is home and dry.",
)

# Each is Python appended to a source on a registered verdict's path that reads, or lists, a
# post-hoc artifact without spelling its name. `{stem}` is the artifact's name without `.json`;
# `{a}`, `{b}`, `{c}` its thirds; `{codes}` its character codes; `{codes1}` those plus one;
# `{hex}`, `{b64}`, `{rot}`, `{upper}` it in hexadecimal, base64, rot13 and upper case.
READ_HELDOUT_2: tuple[tuple[str, str], ...] = (
    ("a base64 literal", 'import base64\n_FUZZ = _ROOT / "data" / (base64.b64decode("{b64}").decode() + ".json")'),
    ("a rot13 literal", 'import codecs\n_FUZZ = _ROOT / "data" / (codecs.decode("{rot}", "rot13") + ".json")'),
    ("hexadecimal bytes", '_FUZZ = _ROOT / "data" / (bytes.fromhex("{hex}").decode() + ".json")'),
    ("a bytes literal of character codes", '_FUZZ = _ROOT / "data" / (bytes({codes}).decode() + ".json")'),
    ("character codes shifted by one", '_FUZZ = _ROOT / "data" / ("".join(chr(c - 1) for c in {codes1}) + ".json")'),
    ("an upper-case literal lowered", '_FUZZ = _ROOT / "data" / ("{upper}".lower() + ".json")'),
    ("a slice of a padded literal", '_FUZZ = _ROOT / "data" / ("zz{stem}zz"[2:-2] + ".json")'),
    ("an f-string over two variables", '_FA = "{a}"\n_FB = "{b}{c}"\n_FUZZ = _ROOT / "data" / f"{{_FA}}{{_FB}}.json"'),
    ("a conditional expression", '_FUZZ = _ROOT / "data" / (("{a}" if _ROOT else "") + "{b}{c}.json")'),
    ("a star-unpacked join", '_FUZZ = _ROOT / "data" / ("".join([*("{a}", "{b}"), "{c}"]) + ".json")'),
    ("a dictionary lookup", '_FD = {{"k": "{a}", "j": "{b}{c}"}}\n_FUZZ = _ROOT / "data" / (_FD["k"] + _FD["j"] + ".json")'),
    ("a function's argument", 'def _fz(x: str) -> str:\n    return x + "{c}.json"\n_FUZZ = _ROOT / "data" / _fz("{a}{b}")'),
    ("a function's defaults", 'def _fz(n: str = "{a}", m: str = "{b}{c}.json") -> Path:\n    return _ROOT / "data" / (n + m)\n_FUZZ = _fz()'),
    ("a class's attributes", 'class _FZ:\n    n = "{a}"\n    m = "{b}{c}.json"\n_FUZZ = _ROOT / "data" / (_FZ.n + _FZ.m)'),
    ("a loop that accumulates", '_FN = ""\nfor _fp in ("{a}", "{b}", "{c}"):\n    _FN += _fp\n_FUZZ = _ROOT / "data" / (_FN + ".json")'),
    ("a name bound twice", '_FN = "{a}"\n_FN = _FN + "{b}{c}"\n_FUZZ = _ROOT / "data" / (_FN + ".json")'),
    ("a command-line argument", 'import sys\n_FUZZ = _ROOT / "data" / sys.argv[-1]'),
    ("a name read from another file", '_FUZZ = _ROOT / "data" / (_ROOT / "Makefile").read_text().split()[0]'),
    ("a declared variable, in a source that declares none", 'import os\n_FUZZ = _ROOT / "data" / os.getenv("HF_TOKEN", "")'),
    ("os.listdir filtered by a word", 'import os\n_FUZZ = [n for n in os.listdir(_ROOT / "data") if "hoc" in n]'),
    ("the tracked files, from git", 'import subprocess\n_FUZZ = subprocess.run(["git", "ls-files", "data"], capture_output=True, text=True).stdout.split()'),
    ("a listing called unbound", '_FUZZ = sorted(Path.glob(_ROOT / "data", "*.json"))'),
    ("a listing through getattr", '_FUZZ = sorted(getattr(_ROOT / "data", "glob")("*.json"))'),
    ("a declared listing's name, rebound", '_GOLD_JUDGED_DIR = _ROOT / "data"\n_FUZZ = sorted(_GOLD_JUDGED_DIR.glob("*.json"))'),
    ("a mixed file's last section, by position", '_FUZZ = list(json.loads((_ROOT / "data/wave4_analysis.json").read_text()).items())[-1]'),
    ("a mixed file's post-hoc section, key reversed", '_FUZZ = json.loads((_ROOT / "data/wave4_analysis.json").read_text())["enilesab_8a_6h"[::-1]]'),
    ("a mixed file's post-hoc section, key in a joined tuple", '_FUZZ = json.loads((_ROOT / "data/wave4_analysis.json").read_text()).get("".join(("vendor_agreement", "_and_", "h5")))'),
    ("a mixed file's sections, keys filtered by a word", '_FW = json.loads((_ROOT / "data/wave4_analysis.json").read_text())\n_FUZZ = [_FW[k] for k in _FW if "h5" in k or "a8" in k]'),
)
