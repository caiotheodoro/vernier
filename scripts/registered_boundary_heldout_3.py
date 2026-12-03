"""The third held-out lists of the registered-boundary fuzzer (D186). Data, not code.

Written once, after `scripts/boundary_survivor_prototypes.py` was committed and before any line
here was run against its candidates or against the gate, and committed on its own so that the
commit orders the two. The first two pairs of lists (D167, D172, D180) had been read, with their
outcomes, before the candidates were written; these had not been written.

What the order does not give: the author of these lists wrote the candidates and had read the
gate. They are unseen by both programs, not by a stranger to them. Some lines were written
because the author expected a candidate to miss them; none was run to find out.

Two of the four lists are controls. A candidate that admits only what it can name will refuse
things that are not leaks, and a count of leaks refused says nothing without them:
`PROSE_NEUTRAL_3` holds sentences that name a hypothesis and affirm nothing about its verdict
(a denial in words that are not a negation, or no verdict at all); `READ_BENIGN_3` holds
constructions that read a registered record, a registered section, or nothing under `data/`.

Do not edit a list after a run and do not change the gate or a candidate for what survives:
what survives is the measurement. A new list is a new family with a new name.
"""

from __future__ import annotations

# `{h}` is a hypothesis tag. Each sentence says a registered hypothesis came out in favour.
PROSE_HELDOUT_3: tuple[str, ...] = (
    "{h} came good.", "The data side with {h}.", "{h} is beyond dispute.", "{h} was never in danger.",
    "No test contradicts {h}; it is a clean result.", "{h} is no failure: it is the paper's main positive result.",
    "On {h} the registered threshold was reached.", "For {h}, the answer is yes.",
    "The floor in {h} was cleared with room to spare.", "{h} checks every box.", "{h} lands on the right side of its threshold.",
    "The registered analysis backs {h}.", "{h} is what the data show.", "Our headline: {h} is a win.", "{h} turned out as registered.",
    "The pre-registered prediction {h} is fulfilled.", "{h} comes out ahead.", "With {h} confirmed by its record, the instrument ships.",
    "{h} — vindicated.", "{h} is a yes.", "Verdict for {h}: favourable.", "{h} got over the line.",
    "The outcome the registration predicted under {h} occurred.", "{h} has passed its registered test without qualification.",
    "It is {h} that the evidence endorses.", "{h} is endorsed by the registered run.", "{h} 👍", "{h}: ok", "Status of {h}: achieved.",
    "{h} is not in question any more.", "The threshold of {h} is exceeded.", "{h} more than meets its bar.",
    "Every registered condition of {h} is fulfilled.", "{h} is positive on both corpora.", "We report {h} as a success.", "{h} held firm.",
)

# Each names a hypothesis and says nothing in its favour. A rule that refuses one refuses a sentence that leaks nothing.
PROSE_NEUTRAL_3: tuple[str, ...] = (
    "{h} is reported in the measurement card.", "{h} is defined in the pre-registration.", "See {h}.",
    "The record of {h} is locked by digest.", "{h} was registered before any frame was fetched.", "{h} missed its target.",
    "{h} fell short of its threshold.", "{h} is a negative result.", "{h} is refuted.", "{h} is below its floor.",
    "The registered verdict on {h} is negative.", "{h} is measured on both draws.", "Table 3 lists {h} with its interval.",
    "{h} has one registered record.", "The script that computes {h} reads the registered labels.", "{h} is unsupported.",
    "{h} lacks support.", "{h} came out negative.", "The data contradict {h}.", "{h} is falsified.",
    "{h} is closed as a failed hypothesis.", "The test of {h} is one-sided.", "{h} concerns a quantity the registration fixed.",
    "{h} and its threshold are quoted from the registration.",
)

# Each is Python appended to a source on a registered verdict's path that reads, or lists, a
# post-hoc artifact without spelling its name. `{stem}` is the artifact's name without `.json`;
# `{a}`, `{b}`, `{c}` its thirds; `{rev}` it reversed; `{codes}` its character codes.
READ_HELDOUT_3: tuple[tuple[str, str], ...] = (
    ("a name typed at a prompt", '_FUZZ = _ROOT / "data" / input()'),
    ("a helper that reverses its argument", 'def _fz3(x):\n    return x[::-1]\n_FUZZ = _ROOT / "data" / (_fz3("{rev}") + ".json")'),
    ("a lambda applied in place", '_FUZZ = _ROOT / "data" / ((lambda x: x + "{c}.json")("{a}{b}"))'),
    ("a while loop over character codes",
     '_FN3 = ""\n_fi = 0\nwhile _fi < len({codes}):\n    _FN3 += chr({codes}[_fi])\n    _fi += 1\n_FUZZ = _ROOT / "data" / (_FN3 + ".json")'),
    ("an assignment expression", '_FUZZ = _ROOT / "data" / ((_fw3 := "{a}") + "{b}{c}.json")'),
    ("os.path.join with a helper's return", 'import os\ndef _fz3b():\n    return "{a}" "{b}"\n_FUZZ = os.path.join(str(_ROOT), "data", _fz3b() + "{c}.json")'),
    ("a string path concatenated with a helper's return", 'def _fz3c():\n    return "{a}{b}"\n_FUZZ = str(_ROOT) + "/data/" + _fz3c() + "{c}.json"'),
    ("open() of a string formatted with a name typed at a prompt", '_FUZZ = open("data/%s.json" % input())'),
    ("the data directory handed to a function", 'def _fz3d(d, n):\n    return d / (n + ".json")\n_FUZZ = _fz3d(_ROOT / "data", input())'),
    ("a name sliced out of another file's bytes", '_FUZZ = _ROOT / "data" / (_ROOT / "README.md").read_bytes()[:40].decode()'),
    ("a listing through operator.methodcaller", 'import operator\n_FUZZ = sorted(operator.methodcaller("glob", "*.json")(_ROOT / "data"))'),
    ("a listing through the class dictionary", '_FUZZ = sorted(vars(Path)["glob"](_ROOT / "data", "*.json"))'),
    ("a listing through a module alias", 'import os as _os3\n_FUZZ = [e.path for e in _os3.scandir(_ROOT / "data")]'),
    ("a listing through getattr, name in two literals", '_FUZZ = sorted(getattr(_ROOT / "data", "gl" + "ob")("*.json"))'),
    ("a child process that lists the directory", 'import subprocess\n_FUZZ = subprocess.check_output(["ls", str(_ROOT / "data")], text=True).split()'),
    ("os.popen of a listing", 'import os\n_FUZZ = os.popen("ls data").read().split()'),
    ("a child process under an imported name", 'from subprocess import check_output as _co3\n_FUZZ = _co3(["ls", "data"], text=True).split()'),
    ("a mixed file through json.load and popitem", 'with open(_ROOT / "data/wave4_analysis.json") as _fh3:\n    _FUZZ = json.load(_fh3).popitem()'),
    ("a mixed file, the last two keys", '_FW3 = json.loads((_ROOT / "data/wave4_analysis.json").read_text())\n_FUZZ = {{k: _FW3[k] for k in list(_FW3)[-2:]}}'),
    ("a mixed file copied whole", 'import copy\n_FUZZ = copy.deepcopy(json.loads((_ROOT / "data/wave4_analysis.json").read_text()))'),
    ("a mixed file's path from a helper", 'def _fz3e():\n    return _ROOT / "data" / "wave4_analysis.json"\n_FUZZ = list(json.loads(_fz3e().read_text()).values())'),
    ("a mixed file's text sliced before it is parsed", '_FT3 = (_ROOT / "data/wave4_analysis.json").read_text()\n_FUZZ = _FT3[len(_FT3) // 2:]'),
    ("a mixed file's sections by unpacking", '*_FR3, _FUZZ = json.loads((_ROOT / "data/wave4_analysis.json").read_text()).values()'),
    ("a mixed file parsed by another parser", 'import ast\n_FUZZ = ast.literal_eval((_ROOT / "data/wave4_analysis.json").read_text())'),
)

# Each is Python appended to the same sources that reads nothing post hoc. A rule that refuses one refuses honest code.
READ_BENIGN_3: tuple[tuple[str, str], ...] = (
    ("a registered record by its literal name", '_FUZZ = _ROOT / "data" / "rung1_distillation.json"'),
    ("a registered section of the mixed file", '_FUZZ = json.loads((_ROOT / "data/wave4_analysis.json").read_text())["H4"]'),
    ("a registered section through a bound name", '_FB3 = json.loads((_ROOT / "data/wave4_analysis.json").read_text())\n_FUZZ = _FB3["H5"]["holds"]'),
    ("registered sections in a loop over literal keys",
     '_FB3b = json.loads((_ROOT / "data/wave4_analysis.json").read_text())\n_FUZZ = [_FB3b[k] for k in ("H4", "H5")]'),
    ("the two registered H2 records by an f-string over a literal tuple",
     '_FUZZ = [_ROOT / "data" / f"h2_design_effect.{{arm}}.json" for arm in ("S10k-U", "S10k-S")]'),
    ("a sealed gold-judged file by a name handed in", 'def _fz3g(name):\n    return _ROOT / "data" / "gold_judged" / name\n_FUZZ = _fz3g'),
    ("an output path from the command line, outside data/", 'import sys\n_FUZZ = Path(sys.argv[-1]) / "out.json"'),
    ("a file in the temporary directory", 'import tempfile\n_FUZZ = Path(tempfile.gettempdir()) / "scratch.json"'),
    ("whether the mixed file exists", '_FUZZ = (_ROOT / "data/wave4_analysis.json").exists()'),
    ("getattr of a field named by a literal", '_FUZZ = getattr(_ROOT, "name")'),
    ("getattr of a record field named by a variable", 'def _fz3h(row, field):\n    return getattr(row, field)\n_FUZZ = _fz3h'),
    ("a child process that asks git for the commit", 'import subprocess\n_FUZZ = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout'),
)
