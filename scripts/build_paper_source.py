"""Package the paper as a standalone source archive, and prove the archive builds on its own.

    python3 scripts/build_paper_source.py                 # writes paper/dist/ (gitignored)
    python3 scripts/build_paper_source.py --verify FILE   # unpack, re-hash, recompile, compare
    python3 scripts/build_paper_source.py --check         # the offline gates only; writes nothing

The archive holds what a TeX build needs and nothing else: `vernier.tex`, `refs.bib`, the
compiled bibliography `vernier.bbl`, every file under `generated/`, a `00README.txt` and a
`MANIFEST.sha256`. It is compiled once from a scratch copy that sits outside the repository, so
a path that reaches back into the checkout fails here rather than at the reader's desk. The
record written beside it, `PAPER_SOURCE.json`, carries the digest of every member, of the
archive, and of the PDF that scratch build produced.

It refuses to package, by default:

- a paper file that differs from HEAD (`--allow-dirty` packages it and says so in the record);
- a generated table that is not what `scripts/export_paper_tables.py` writes from the committed
  result files now;
- a build stamp (`generated/provenance.tex`) that is stale: its card digest, label count, claim
  count and verdict must equal the committed card's, and the commit it names must hold the same
  paper sources as the ones being packaged, the stamp file itself aside. The stamp names the
  commit the tables were generated at, which is necessarily the parent of the commit that
  records the stamp; this check is what makes that one-commit lag harmless;
- an `\\input`, `\\bibliography` or `\\includegraphics` that is not a member of the archive;
- a compile that leaves an undefined reference or citation, or a horizontal box more than five
  points too wide.

The second engine: where `pdflatex` is installed the archive is compiled again with `refs.bib`
withheld, so the shipped `.bbl` is what resolves the citations. Where it is not installed, or
where its TeX installation lacks a package the paper loads, the record says which, and the
archive is still written: that is a gap in the machine, not a finding about the archive.

Nothing here uploads. No venue is contacted. Deterministic in the same sense as
`scripts/build_release.py`, whose tar and gzip writers it uses: `tar_sha256` depends only on
the commit; the gzip bytes also depend on the zlib build.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_release as br  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier-paper-source/1"
RECORD_NAME = "PAPER_SOURCE.json"
MAIN = "vernier"
STAMP = "generated/provenance.tex"
# The \date of the paper, 2026-11-30 00:00 UTC: the same epoch `make paper` builds under.
SOURCE_DATE_EPOCH = 1795996800
OVERFULL_LIMIT_PT = 5.0

_INPUT = re.compile(r"\\(?:input|include)\{([^}]+)\}")
_BIB = re.compile(r"\\bibliography\{([^}]+)\}")
_GRAPHIC = re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}")
_REV = re.compile(r"\\newcommand\{\\vernierGitRev\}\{([^}]*)\}")
_OVERFULL = re.compile(r"Overfull \\hbox \(([0-9]+(?:\.[0-9]+)?)pt too wide\)([^\n]*)")
_LOG_PROBLEMS = (
    re.compile(r"(?:LaTeX|Package natbib) Warning: (?:Reference|Citation) [^\n]* undefined[^\n]*"),
    re.compile(r"LaTeX Warning: There were undefined references[^\n]*"),
    re.compile(r"LaTeX Warning: Label [^\n]* multiply defined[^\n]*"),
    re.compile(r"^! [^\n]*", re.M),
)


class PaperSourceError(RuntimeError):
    """The archive cannot be built or does not verify. The message says which file and why."""


def _strip_comments(tex: str) -> str:
    return re.sub(r"(?<!\\)%[^\n]*", "", tex)


def source_members(repo: Path, *, allow_dirty: bool = False) -> tuple[list[br.Member], bool]:
    """The tracked files under `paper/`, with paths relative to it, proved equal to HEAD."""
    members, dirty = br.tracked_members(repo, allow_dirty=allow_dirty)
    paper = [
        br.Member(m.path.removeprefix("paper/"), m.data)
        for m in members
        if m.path.startswith("paper/")
    ]
    if not any(m.path == f"{MAIN}.tex" for m in paper):
        raise PaperSourceError(f"paper/{MAIN}.tex is not tracked")
    if allow_dirty and not dirty:
        dirty = bool(br._git(repo, "status", "--porcelain", "--", "paper").strip())
    return paper, dirty


def check_closed(members: list[br.Member]) -> None:
    """Every file the TeX source names is in the archive, and none sits outside it."""
    have = {m.path for m in members}
    for m in members:
        if not m.path.endswith(".tex"):
            continue
        tex = _strip_comments(m.data.decode())
        wanted = [(n if n.endswith(".tex") else f"{n}.tex") for n in _INPUT.findall(tex)]
        wanted += [f"{n.strip()}.bib" for group in _BIB.findall(tex) for n in group.split(",")]
        wanted += _GRAPHIC.findall(tex)
        for name in wanted:
            if name.startswith(("/", "..")) or "/../" in name:
                raise PaperSourceError(f"{m.path}: reads {name}, which is outside the archive")
            if name not in have:
                raise PaperSourceError(f"{m.path}: reads {name}, which is not in the archive")


def check_generated_fresh(repo: Path, members: list[br.Member]) -> None:
    """The generated tables are what the generator writes from the committed result files."""
    import export_paper_tables as ept

    data = ept._load()
    fresh = {f"generated/{name}.tex": tex for name, tex in ept.build_all(data).items()}
    have = {m.path: m.data.decode() for m in members if m.path.startswith("generated/")}
    for path in sorted(set(fresh) | set(have) - {STAMP}):
        if path not in have:
            raise PaperSourceError(f"paper/{path}: the generator writes it and it is not tracked")
        if path not in fresh:
            raise PaperSourceError(f"paper/{path}: tracked, and the generator no longer writes it")
        if have[path] != fresh[path]:
            raise PaperSourceError(f"paper/{path}: stale; run `make paper-tables` and commit")
    rev = re.compile(r"^\\newcommand\{\\vernierGitRev\}\{[^}]*\}\n", re.M)
    if rev.sub("", have.get(STAMP, "")) != rev.sub("", ept._provenance(data)):
        raise PaperSourceError(
            f"paper/{STAMP}: card digest, label count, claim count or verdict is not the "
            "committed card's; run `make paper-tables` and commit"
        )


def stamp_rev(members: list[br.Member]) -> str:
    stamp = next((m for m in members if m.path == STAMP), None)
    found = _REV.search(stamp.data.decode()) if stamp else None
    if not found or not found.group(1):
        raise PaperSourceError(f"paper/{STAMP}: carries no \\vernierGitRev")
    return found.group(1)


def check_stamp(repo: Path, members: list[br.Member]) -> str:
    """The commit the footer names holds the paper sources being packaged. Returns its full id."""
    rev = stamp_rev(members)
    resolved = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"],
        capture_output=True, text=True,
    )
    if resolved.returncode:
        raise PaperSourceError(
            f"paper/{STAMP}: names commit {rev}, which this clone does not hold "
            "(a shallow clone cannot check the stamp; fetch the history)"
        )
    full = resolved.stdout.strip()
    if subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", full, "HEAD"]).returncode:
        raise PaperSourceError(f"paper/{STAMP}: names commit {rev}, which is not an ancestor of HEAD")
    for m in members:
        if m.path == STAMP:
            continue
        then = subprocess.run(
            ["git", "-C", str(repo), "show", f"{full}:paper/{m.path}"], capture_output=True
        )
        if then.returncode or then.stdout != m.data:
            raise PaperSourceError(
                f"paper/{STAMP}: names commit {rev}, where paper/{m.path} is not the file being "
                "packaged. Commit the paper, run `make paper-tables`, and commit the stamp."
            )
    return full


def compile_scratch(members: list[br.Member], *, tectonic: str) -> dict[str, bytes]:
    """Compile the members in a directory outside the repository. Returns pdf, bbl and log."""
    with tempfile.TemporaryDirectory(prefix="vernier-paper-source-") as tmp:
        root = Path(tmp)
        for m in members:
            target = root / m.path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(m.data)
        env = {**os.environ, "SOURCE_DATE_EPOCH": str(SOURCE_DATE_EPOCH)}
        run = subprocess.run(
            [tectonic, "-X", "compile", "--keep-logs", "--keep-intermediates", f"{MAIN}.tex"],
            cwd=root, env=env, capture_output=True, text=True,
        )
        if run.returncode:
            raise PaperSourceError(f"the archive does not compile on its own:\n{run.stderr[-3000:]}")
        out = {ext: (root / f"{MAIN}.{ext}").read_bytes() for ext in ("pdf", "bbl", "log")}
    problems = log_problems(out["log"].decode(errors="replace"))
    if problems:
        raise PaperSourceError("the scratch build is not clean:\n  " + "\n  ".join(problems))
    return out


_USEPACKAGE = re.compile(r"\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}")


def packages_not_installed(members: list[br.Member], *, kpsewhich: str | None = None) -> list[str]:
    """The packages `vernier.tex` loads that the TeX installation on PATH does not hold.

    A TeX Live without, say, `lmodern` cannot say anything about the archive: the failure is
    the machine's. It is told apart from a failure of the archive here, by asking `kpsewhich`
    for each package before pdflatex runs, and only for packages the archive does not ship
    itself. Empty when `kpsewhich` is not installed: then pdflatex runs and its own error
    stands."""
    exe = kpsewhich or shutil.which("kpsewhich")
    if not exe:
        return []
    main = next(m for m in members if m.path == f"{MAIN}.tex")
    shipped = {m.path for m in members}
    names = [
        n.strip()
        for group in _USEPACKAGE.findall(_strip_comments(main.data.decode()))
        for n in group.split(",")
    ]
    missing = []
    for name in dict.fromkeys(names):
        if f"{name}.sty" in shipped:
            continue
        found = subprocess.run([exe, f"{name}.sty"], capture_output=True, text=True)
        if found.returncode or not found.stdout.strip():
            missing.append(f"{name}.sty")
    return missing


def pdflatex_from_bbl(members: list[br.Member]) -> dict[str, Any] | str:
    """Three pdflatex passes over the archive without `refs.bib`: the shipped `.bbl` must be
    enough. A string saying why when the check could not run on this machine: pdflatex is not
    installed, or its TeX installation lacks a package the paper loads. Either is recorded,
    and neither is a statement about the archive."""
    exe = shutil.which("pdflatex")
    if not exe:
        return "not run: pdflatex is not on PATH"
    missing = packages_not_installed(members)
    if missing:
        return (
            "not run: the TeX installation pdflatex uses on this machine lacks "
            + ", ".join(missing)
        )
    with tempfile.TemporaryDirectory(prefix="vernier-paper-source-") as tmp:
        root = Path(tmp)
        for m in members:
            if m.path == "refs.bib":
                continue
            target = root / m.path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(m.data)
        for _ in range(3):
            run = subprocess.run(
                [exe, "-interaction=nonstopmode", "-halt-on-error", MAIN],
                cwd=root, capture_output=True, text=True, errors="replace",
            )
            if run.returncode:
                raise PaperSourceError(f"pdflatex from the shipped .bbl fails:\n{run.stdout[-3000:]}")
        log = (root / f"{MAIN}.log").read_text(errors="replace")
    problems = log_problems(log)
    if problems:
        raise PaperSourceError("pdflatex from the shipped .bbl is not clean:\n  " + "\n  ".join(problems))
    written = re.search(r"Output written on [^\n]*?\((\d+) pages?", log)
    banner = re.search(r"^This is ([^\n]*)", log)
    return {
        "pages": int(written.group(1)) if written else 0,
        "engine": banner.group(1).split(" (preloaded")[0].strip() if banner else "pdflatex",
    }


def log_problems(log: str) -> list[str]:
    found = [m.group(0) for pattern in _LOG_PROBLEMS for m in pattern.finditer(log)]
    found += [
        f"Overfull \\hbox ({width}pt too wide){where}"
        for width, where in _OVERFULL.findall(log)
        if float(width) > OVERFULL_LIMIT_PT
    ]
    return found


def log_pages(log: str) -> int:
    """Pages shipped, from the `[n]` marks TeX writes to its log as each page leaves."""
    return max((int(n) for n in re.findall(r"\[(\d+)(?=[\]\s{<])", log)), default=0)


def paper_version(repo: Path) -> str:
    """`CITATION.cff`'s version (the paper's), or the package version where there is none."""
    cff = repo / "CITATION.cff"
    found = re.search(r'^version:\s*"?([^"\n]+)"?\s*$', cff.read_text(), re.M) if cff.exists() else None
    return found.group(1).strip() if found else br._version(repo)


def readme_text(*, version: str, commit: str, stamp: str, dirty: bool) -> str:
    return (
        "When a Model Judge Certifies a Dataset: Asymmetric Over-Calling, Worker Clustering,\n"
        "and Unresolved Margins in Egocentric-10K -- standalone TeX source.\n\n"
        f"Repository version {version}, commit {commit}"
        f"{' (working tree differed from it)' if dirty else ''}.\n"
        f"The page footer names commit {stamp}: the commit the tables were generated at, which\n"
        "holds the same paper sources as this archive.\n\n"
        "Build, either of:\n"
        f"  tectonic -X compile {MAIN}.tex\n"
        f"  pdflatex {MAIN} && pdflatex {MAIN} && pdflatex {MAIN}     (uses the shipped {MAIN}.bbl)\n\n"
        f"Files under generated/ are written by scripts/export_paper_tables.py in the repository\n"
        "from committed result files; they are not edited by hand, and Appendix F of the paper\n"
        "names the result file behind each. Check this copy with: sha256sum -c MANIFEST.sha256\n\n"
        "Text CC BY 4.0; code and data Apache-2.0. https://github.com/caiotheodoro/vernier\n"
    )


def build(
    repo: Path, out: Path, *, allow_dirty: bool = False, tectonic: str | None = None,
    compile_: bool = True,
) -> dict[str, Any]:
    members, dirty = source_members(repo, allow_dirty=allow_dirty)
    br.check_public(members, bundle="paper-source", forbid_media=False)
    check_closed(members)
    if not dirty:
        check_generated_fresh(repo, members)
        stamp_full = check_stamp(repo, members)
    else:
        stamp_full = ""
    commit = br._git(repo, "rev-parse", "HEAD").strip()
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "version": paper_version(repo),
        "commit": commit,
        "dirty": dirty,
        "stamp": {"rev": stamp_rev(members), "commit": stamp_full or None, "checked": not dirty},
    }
    if not compile_:
        return record
    exe = tectonic or shutil.which("tectonic")
    if not exe:
        raise PaperSourceError("tectonic is not on PATH; the archive is not written uncompiled")
    built = compile_scratch(members, tectonic=exe)
    members = sorted(
        [
            *members,
            br.Member(f"{MAIN}.bbl", built["bbl"]),
            br.Member(
                "00README.txt",
                readme_text(
                    version=record["version"], commit=commit[:12],
                    stamp=record["stamp"]["rev"], dirty=dirty,
                ).encode(),
            ),
        ],
        key=lambda m: m.path,
    )
    members.append(br.Member(br.MANIFEST_NAME, br.manifest_text(members).encode()))
    # tectonic always re-runs BibTeX, so the shipped .bbl is exercised by a second engine, with
    # refs.bib withheld, when one is installed. Its absence is recorded, not hidden.
    second = pdflatex_from_bbl(members)
    pages = log_pages(built["log"].decode(errors="replace"))
    if isinstance(second, dict) and pages and second["pages"] != pages:
        raise PaperSourceError(
            f"pdflatex from the shipped .bbl gives {second['pages']} pages, tectonic {pages}"
        )
    short = commit[:12] + ("-dirty" if dirty else "")
    prefix = f"vernier-paper-source-{record['version']}-{short}"
    mtime = int(br._git(repo, "show", "-s", "--format=%ct", "HEAD").strip())
    tar = br.tar_bytes(members, prefix=prefix, mtime=mtime)
    gz = br.gzip_bytes(tar)
    banner = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout
    found = re.search(r"tectonic \d+(?:\.\d+)+", banner, re.I)
    version = found.group(0).lower() if found else banner.strip()
    record.update(
        {
            "archive": {
                "file": f"{prefix}.tar.gz", "bytes": len(gz), "sha256": br._sha256(gz),
                "tar_sha256": br._sha256(tar), "prefix": prefix,
            },
            "files": [{"path": m.path, "bytes": len(m.data), "sha256": m.sha256} for m in members],
            "pdf": {
                "sha256": br._sha256(built["pdf"]), "bytes": len(built["pdf"]),
                "pages": pages, "source_date_epoch": SOURCE_DATE_EPOCH,
                "engine": version,
            },
            "pdflatex_from_bbl": second,
        }
    )
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{prefix}.tar.gz").write_bytes(gz)
    (out / f"{prefix}.pdf").write_bytes(built["pdf"])
    (out / RECORD_NAME).write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return record


def verify(archive: Path, *, tectonic: str | None = None, compile_: bool = True) -> dict[str, Any]:
    """Unpack an archive, check it against its own manifest and the record beside it, and
    recompile it. Raises on the first difference."""
    gz = archive.read_bytes()
    record_path = archive.parent / RECORD_NAME
    record = json.loads(record_path.read_text()) if record_path.exists() else None
    if record and record["archive"]["file"] == archive.name and record["archive"]["sha256"] != br._sha256(gz):
        raise PaperSourceError(f"{archive.name}: bytes are not the ones {RECORD_NAME} records")
    members: list[br.Member] = []
    with tarfile.open(fileobj=io.BytesIO(gz), mode="r:gz") as tar:
        for info in tar:
            if not info.isfile() or info.name.startswith("/") or ".." in Path(info.name).parts:
                raise PaperSourceError(f"{archive.name}: member {info.name} is not a plain file")
            handle = tar.extractfile(info)
            assert handle is not None
            members.append(br.Member(info.name.split("/", 1)[1], handle.read()))
    by_path = {m.path: m for m in members}
    manifest = by_path.get(br.MANIFEST_NAME)
    if manifest is None:
        raise PaperSourceError(f"{archive.name}: no {br.MANIFEST_NAME}")
    listed: dict[str, str] = {}
    for line in manifest.data.decode().splitlines():
        digest, path = line.split("  ", 1)
        listed[path] = digest
    if set(listed) != set(by_path) - {br.MANIFEST_NAME}:
        raise PaperSourceError(f"{archive.name}: members are not the ones its manifest lists")
    for path, digest in listed.items():
        if hashlib.sha256(by_path[path].data).hexdigest() != digest:
            raise PaperSourceError(f"{archive.name}: {path} does not match its manifest digest")
    check_closed(members)
    result: dict[str, Any] = {"archive": archive.name, "files": len(members), "manifest": "ok"}
    if compile_:
        exe = tectonic or shutil.which("tectonic")
        if not exe:
            raise PaperSourceError("tectonic is not on PATH; pass --no-compile to check digests only")
        pdf = compile_scratch([m for m in members if m.path != br.MANIFEST_NAME], tectonic=exe)["pdf"]
        result["pdf_sha256"] = br._sha256(pdf)
        if record and record["archive"]["file"] == archive.name:
            if record["pdf"]["sha256"] != result["pdf_sha256"]:
                raise PaperSourceError(
                    f"{archive.name}: recompiled PDF {result['pdf_sha256']} is not the recorded "
                    f"{record['pdf']['sha256']} (engine here may differ from {record['pdf']['engine']})"
                )
            result["pdf"] = "equals the recorded build"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, default=_REPO_ROOT / "paper" / "dist")
    parser.add_argument("--verify", type=Path, metavar="FILE", help="verify a built archive")
    parser.add_argument("--check", action="store_true", help="run the offline gates; write nothing")
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--no-compile", action="store_true", help="with --verify: digests only")
    parser.add_argument("--tectonic", help="path to the tectonic binary (default: from PATH)")
    args = parser.parse_args(argv)
    try:
        if args.verify:
            result = verify(args.verify, tectonic=args.tectonic, compile_=not args.no_compile)
        elif args.check:
            result = build(_REPO_ROOT, args.out, allow_dirty=args.allow_dirty, compile_=False)
        else:
            result = build(_REPO_ROOT, args.out, allow_dirty=args.allow_dirty, tectonic=args.tectonic)
            result = {k: result[k] for k in ("version", "commit", "dirty", "stamp", "archive", "pdf", "pdflatex_from_bbl")}
    except (PaperSourceError, br.ReleaseError) as exc:
        print(f"build_paper_source: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
