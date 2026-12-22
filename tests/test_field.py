"""The comparison of two versions of the audit on real repositories, here on two small ones."""

from __future__ import annotations

import pytest

import field


@pytest.fixture
def listed(make_repo, git, tmp_path, monkeypatch):
    """A list of two repositories, and a cache of its own."""
    monkeypatch.setattr(field, "CACHE", tmp_path / "cache")
    lines = ["# two of them"]
    for name in ("one", "two"):
        root = make_repo({"README.md": f"# {name}\n"}, message="✨ feat: start")
        commit = git(root, "rev-parse", "HEAD").strip()
        lines.append(f"{root.as_uri()} {commit}  # {name}")
    path = tmp_path / "field.txt"
    path.write_text("\n".join(lines) + "\n")
    return path


def test_the_list_names_an_address_and_a_whole_commit():
    found = field.repositories(field.LIST.read_text(encoding="utf-8"))
    assert len(found) >= 10
    for address, commit in found:
        assert address.startswith("https://github.com/")
        assert len(commit) == 40
    assert len({address for address, _ in found}) == len(found)


def test_the_same_audit_changes_nothing(capsys, listed):
    argv = ["--list", str(listed), "--against", "HEAD", "--profile", "starter"]
    assert field.main(argv) == 0
    out = capsys.readouterr().out
    assert out.startswith("2 repositories, HEAD and this copy\n")
    assert "before " in out
    # the clones are there: a second run needs the network no more
    assert len([path for path in field.CACHE.iterdir() if path.is_dir()]) == 2
    assert field.main([*argv, "--rule", "DOC-01"]) == 0
    assert capsys.readouterr().out.count("after  ") == 2


def item(status: str, level: str = "must") -> dict[str, str]:
    return {"status": status, "level": level, "detail": f"it is a {status}"}


def test_the_report_counts_rules_and_names_no_repository():
    before = [
        {"DOC-01": item("fail")},
        {"DOC-01": item("fail")},
        {"DOC-01": item("pass")},
    ]
    after = [
        {"DOC-01": item("pass")},
        {"DOC-01": item("pass")},
        {"DOC-01": item("pass")},
    ]
    text = field.report(before, after)
    assert "before fail 0.7, pass 0.3; must that fail 0.7" in text
    assert "after  pass 1.0; must that fail 0.0" in text
    assert text.splitlines()[-1] == "DOC-01: fail -> pass in 2 of 3"
    assert field.report(after, after).endswith("no rule changed its status")


def test_a_commit_that_does_not_exist_is_an_error(listed, make_repo):
    root = make_repo({"README.md": "# x\n"}, message="✨ feat: start")
    listed.write_text(f"{root.as_uri()} {'0' * 40}\n")
    with pytest.raises(SystemExit, match="error: git fetch"):
        field.main(["--list", str(listed), "--against", "HEAD"])
