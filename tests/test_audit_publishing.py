"""The jobs that publish: by a step of their own, or through a command or a script they call."""

from __future__ import annotations

import pytest

import kanon_reader

# --------------------------------------------------------------------------- the commands


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("pnpm publish", True),
        ("pnpm -r publish --access public", True),
        ("pnpm --filter ./packages/core publish", True),
        ("pnpm --recursive --access public publish", True),
        ("pnpm changeset publish", True),
        ("npx lerna publish from-package --yes", True),
        ("npm stage publish --provenance", True),
        ("yarn workspaces foreach -A npm publish", True),
        ("pnpm -r build", False),
        ("pnpm -r run build && echo done", False),
        ("pnpm install --frozen-lockfile", False),
        ("npm run prepublishOnly", False),
        ("changeset version", False),
        ("pnpm" + " -r" * 5000 + " build", False),
    ],
)
def test_what_uploads_to_a_registry(line, expected):
    assert bool(kanon_reader.PUBLISH_STEP.search(line)) is expected
