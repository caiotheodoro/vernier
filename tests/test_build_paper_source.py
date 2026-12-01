"""`scripts/build_paper_source.py` -- the standalone paper archive is closed over its own files,
refuses a stale build stamp, and does not verify once a member is changed (D112)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build_paper_source as bps  # noqa: E402
import build_release as br  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent
_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_AUTHOR_DATE": "2026-01-02T03:04:05Z", "GIT_COMMITTER_DATE": "2026-01-02T03:04:05Z",
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
    "PATH": "/usr/bin:/bin:/usr/local/bin",
}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=_ENV
    ).stdout.strip()


def _stamp(rev: str) -> str:
    return f"\\newcommand{{\\vernierGitRev}}{{{rev}}}\n\\newcommand{{\\vernierCardDigest}}{{abc}}\n"


def _paper_repo(root: Path) -> Path:
    """A repository whose paper was committed, then stamped with that commit: the real order."""
    (root / "paper" / "generated").mkdir(parents=True)
    (root / "paper" / "vernier.tex").write_text(
        "\\documentclass{article}\n\\input{generated/provenance}\n% \\input{../secret}\n"
        "\\begin{document}\n\\input{generated/table}\n\\bibliography{refs}\n\\end{document}\n"
    )
    (root / "paper" / "refs.bib").write_text("@misc{a, title={A}}\n")
    (root / "paper" / "generated" / "table.tex").write_text("1 & 2 \\\\\n")
    (root / "paper" / "generated" / "provenance.tex").write_text(_stamp("0000000"))
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "paper")
    (root / "paper" / "generated" / "provenance.tex").write_text(_stamp(_git(root, "rev-parse", "--short", "HEAD")))
    _git(root, "commit", "-q", "-am", "stamp")
    return root


def _commit(repo: Path, rel: str, text: str) -> None:
    (repo / rel).write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"edit {rel}")


def test_members_are_the_tracked_paper_files_and_the_source_is_closed(tmp_path: Path) -> None:
    repo = _paper_repo(tmp_path / "r")
    (repo / "paper" / "vernier.pdf").write_bytes(b"%PDF untracked build output")
    members, dirty = bps.source_members(repo)
    assert not dirty
    assert [m.path for m in members] == [
        "generated/provenance.tex", "generated/table.tex", "refs.bib", "vernier.tex",
    ]
    bps.check_closed(members)  # the commented-out \input{../secret} is not read


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("\\input{generated/missing}", "not in the archive"),
        ("\\input{../data/result}", "outside the archive"),
        ("\\includegraphics[width=1cm]{fig.pdf}", "not in the archive"),
        ("\\bibliography{refs,other}", "not in the archive"),
    ],
)
def test_a_source_that_reads_past_the_archive_is_refused(tmp_path: Path, line: str, why: str) -> None:
    repo = _paper_repo(tmp_path / "r")
    members, _ = bps.source_members(repo)
    tex = next(m for m in members if m.path == "vernier.tex")
    broken = [m for m in members if m is not tex] + [br.Member("vernier.tex", tex.data + line.encode())]
    with pytest.raises(bps.PaperSourceError, match=why):
        bps.check_closed(broken)


def test_the_stamp_is_accepted_one_commit_after_the_sources_it_names(tmp_path: Path) -> None:
    repo = _paper_repo(tmp_path / "r")
    members, _ = bps.source_members(repo)
    assert bps.check_stamp(repo, members) == _git(repo, "rev-parse", "HEAD~1")
    # A later commit that leaves paper/ alone does not make the stamp stale.
    _commit(repo, "README.md", "unrelated\n")
    assert bps.check_stamp(repo, bps.source_members(repo)[0]) == _git(repo, "rev-parse", "HEAD~2")


@pytest.mark.parametrize("rel", ["paper/vernier.tex", "paper/refs.bib", "paper/generated/table.tex"])
def test_a_paper_change_after_the_stamp_makes_it_stale(tmp_path: Path, rel: str) -> None:
    repo = _paper_repo(tmp_path / "r")
    _commit(repo, rel, (repo / rel).read_text() + "% changed\n")
    with pytest.raises(bps.PaperSourceError, match="is not the file being packaged"):
        bps.check_stamp(repo, bps.source_members(repo)[0])


def test_a_stamp_naming_an_unknown_or_unrelated_commit_is_refused(tmp_path: Path) -> None:
    repo = _paper_repo(tmp_path / "r")
    _commit(repo, "paper/generated/provenance.tex", _stamp("deadbee"))
    with pytest.raises(bps.PaperSourceError, match="does not hold"):
        bps.check_stamp(repo, bps.source_members(repo)[0])
    _git(repo, "checkout", "-q", "--orphan", "side")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "side")
    side = _git(repo, "rev-parse", "--short", "HEAD")
    _git(repo, "checkout", "-q", "-f", "master") if "master" in _git(repo, "branch") else _git(repo, "checkout", "-q", "-f", "main")
    _commit(repo, "paper/generated/provenance.tex", _stamp(side))
    with pytest.raises(bps.PaperSourceError, match="not an ancestor"):
        bps.check_stamp(repo, bps.source_members(repo)[0])
    _commit(repo, "paper/generated/provenance.tex", "nothing\n")
    with pytest.raises(bps.PaperSourceError, match="carries no"):
        bps.check_stamp(repo, bps.source_members(repo)[0])


def test_a_dirty_paper_is_refused_unless_allowed(tmp_path: Path) -> None:
    repo = _paper_repo(tmp_path / "r")
    (repo / "paper" / "vernier.tex").write_text("changed\n")
    with pytest.raises(br.ReleaseError, match="differs from HEAD"):
        bps.source_members(repo)
    assert bps.source_members(repo, allow_dirty=True)[1] is True


def test_log_problems_reads_both_engines_logs() -> None:
    log = (
        "Package natbib Warning: Citation `x' on page 1 undefined on input line 9.\n"
        "LaTeX Warning: Reference `tab:y' on page 2 undefined on input line 12.\n"
        "Overfull \\hbox (3.25pt too wide) in paragraph at lines 40--44\n"
        "Overfull \\hbox (27.5pt too wide) in alignment at lines 233--240\n"
        "! Undefined control sequence.\n"
        "[1{/a/b.map}] [2] [3<./fig.pdf>]\n[21]\n[22] (./vernier.aux)\n"
    )
    problems = bps.log_problems(log)
    assert len(problems) == 4 and not any("3.25pt" in p for p in problems)
    assert bps.log_pages(log) == 22
    assert bps.log_problems("Underfull \\hbox (badness 1622) in paragraph\n[1]\n") == []


def _archive(tmp_path: Path, members: list[br.Member]) -> Path:
    members = sorted(members, key=lambda m: m.path)
    members.append(br.Member(br.MANIFEST_NAME, br.manifest_text(members).encode()))
    path = tmp_path / "vernier-paper-source-x.tar.gz"
    path.write_bytes(br.gzip_bytes(br.tar_bytes(members, prefix="vernier-paper-source-x", mtime=0)))
    return path


def test_verify_accepts_an_intact_archive_and_names_a_changed_member(tmp_path: Path) -> None:
    repo = _paper_repo(tmp_path / "r")
    members, _ = bps.source_members(repo)
    good = _archive(tmp_path, members)
    assert bps.verify(good, compile_=False) == {"archive": good.name, "files": 5, "manifest": "ok"}

    # One byte changed after the manifest was written.
    listed = sorted(members, key=lambda m: m.path)
    manifest = br.Member(br.MANIFEST_NAME, br.manifest_text(listed).encode())
    tampered = [br.Member(m.path, m.data + b"%") if m.path == "refs.bib" else m for m in listed]
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(br.gzip_bytes(br.tar_bytes([*tampered, manifest], prefix="p", mtime=0)))
    with pytest.raises(bps.PaperSourceError, match="refs.bib does not match"):
        bps.verify(bad, compile_=False)

    # A member the manifest does not list.
    bad.write_bytes(br.gzip_bytes(br.tar_bytes([*listed, br.Member("extra.tex", b"x"), manifest], prefix="p", mtime=0)))
    with pytest.raises(bps.PaperSourceError, match="not the ones its manifest lists"):
        bps.verify(bad, compile_=False)


def test_verify_checks_the_archive_against_the_record_beside_it(tmp_path: Path) -> None:
    repo = _paper_repo(tmp_path / "r")
    good = _archive(tmp_path, bps.source_members(repo)[0])
    (tmp_path / bps.RECORD_NAME).write_text(
        '{"archive": {"file": "%s", "sha256": "%s"}}' % (good.name, "0" * 64)
    )
    with pytest.raises(bps.PaperSourceError, match="not the ones PAPER_SOURCE.json records"):
        bps.verify(good, compile_=False)


def test_the_committed_paper_is_closed_and_its_tables_are_fresh() -> None:
    """The real `paper/`: every file it reads is tracked beside it, and no table is stale."""
    members, _ = bps.source_members(_REPO, allow_dirty=True)
    bps.check_closed(members)
    bps.check_generated_fresh(_REPO, members)
    assert bps.paper_version(_REPO).startswith("paper-v")


def _fake_kpsewhich(tmp_path: Path, have: set[str]) -> str:
    """A stand-in for `kpsewhich`: finds the named files and nothing else."""
    exe = tmp_path / "kpsewhich"
    known = " ".join(sorted(have))
    exe.write_text(f'#!/bin/sh\nfor f in {known}; do [ "$1" = "$f" ] && echo "/tex/$f" && exit 0; done\nexit 1\n')
    exe.chmod(0o755)
    return str(exe)


def test_a_package_the_tex_installation_lacks_is_named_and_one_the_archive_ships_is_not(tmp_path: Path) -> None:
    tex = (
        "\\documentclass{article}\n\\usepackage[T1]{fontenc}\n\\usepackage{lmodern}\n"
        "\\usepackage{amsmath,amssymb}\n% \\usepackage{commented}\n\\usepackage{local}\n"
    )
    members = [br.Member("vernier.tex", tex.encode()), br.Member("local.sty", b"")]
    full = _fake_kpsewhich(tmp_path, {"fontenc.sty", "lmodern.sty", "amsmath.sty", "amssymb.sty"})
    assert bps.packages_not_installed(members, kpsewhich=full) == []
    partial = _fake_kpsewhich(tmp_path, {"fontenc.sty", "amsmath.sty"})
    assert bps.packages_not_installed(members, kpsewhich=partial) == ["lmodern.sty", "amssymb.sty"]


def test_the_second_engine_is_recorded_as_not_run_and_not_as_a_failure_of_the_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    members = [br.Member("vernier.tex", b"\\documentclass{article}\n\\usepackage{lmodern}\n")]
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert bps.pdflatex_from_bbl(members) == "not run: pdflatex is not on PATH"
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(bps, "packages_not_installed", lambda members: ["lmodern.sty"])
    said = bps.pdflatex_from_bbl(members)
    assert isinstance(said, str) and said.startswith("not run:") and "lmodern.sty" in said
