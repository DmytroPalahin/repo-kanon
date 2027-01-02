"""Pack the audit into one file that Python runs: python3 repo-kanon.pyz [PATH] [options].

    python3 tools/one_file.py [--out dist/repo-kanon.pyz] [--revision HEAD]

The file is a zip archive with a __main__.py, the form of the zipapp module of the standard
library: the two scripts of the audit, the texts of the rules they quote, and the license.
Everything comes from a commit, so a file that is not in Git is not in the archive. The same
commit gives the same bytes on every machine: the names are sorted, the dates are fixed and
nothing is compressed, since two versions of zlib may pack the same text in two ways.
docs/adr/0009-the-audit-also-ships-as-one-file.md says why it is this form.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
SKILL = "skills/repo-kanon"
REFERENCES = f"{SKILL}/references/"
# the name in the archive: the file of the repository. The texts of the rules come on top
FILES = {
    "__main__.py": "tools/one_file_main.py",
    "LICENSE": "LICENSE",
    "scripts/audit.py": f"{SKILL}/scripts/audit.py",
    "scripts/kanon_reader.py": f"{SKILL}/scripts/kanon_reader.py",
}
SHEBANG = b"#!/usr/bin/env python3\n"
OLDEST = (1980, 1, 1, 0, 0, 0)  # the first date a zip archive can hold
UNIX = 3  # the system that made an entry; Python writes the one it runs on


def git(*args: str) -> bytes:
    """What a git command prints, as bytes: a file comes as it was committed."""
    executable: str | None = shutil.which("git")
    if executable is None:
        raise SystemExit("error: git is not installed")
    result = subprocess.run(
        [executable, *args], cwd=ROOT, capture_output=True, check=False
    )
    if result.returncode:
        reason = result.stderr.decode("utf-8", "replace").strip()
        raise SystemExit(f"error: git {args[0]}: {reason}")
    return result.stdout


def contents(revision: str) -> dict[str, bytes]:
    """{name in the archive: bytes} of a commit."""
    listed = git("ls-tree", "--name-only", "-z", revision, REFERENCES).decode("utf-8")
    texts = {
        f"references/{path[len(REFERENCES) :]}": path
        for path in listed.split("\0")
        if path.endswith(".md")
    }
    if not texts:
        raise SystemExit(f"error: {revision} has no {REFERENCES}*.md")
    return {
        name: git("cat-file", "blob", f"{revision}:{path}")
        for name, path in {**FILES, **texts}.items()
    }


def packed(files: dict[str, bytes]) -> bytes:
    """The archive, which starts with the line that lets a shell run it."""
    buffer = io.BytesIO()
    buffer.write(SHEBANG)
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for name in sorted(files):
            entry = zipfile.ZipInfo(name, OLDEST)
            entry.create_system = UNIX
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, files[name])
    return buffer.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pack the audit into one file that Python runs."
    )
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "repo-kanon.pyz")
    parser.add_argument("--revision", default="HEAD", help="the commit to pack")
    options = parser.parse_args(argv)
    files = contents(options.revision)
    data = packed(files)
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_bytes(data)
    options.out.chmod(0o755)
    shown = os.path.relpath(options.out)
    digest = hashlib.sha256(data).hexdigest()
    sys.stdout.write(f"{shown}: {len(files)} files, sha256 {digest}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
