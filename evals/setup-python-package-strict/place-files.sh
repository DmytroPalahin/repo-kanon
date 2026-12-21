#!/usr/bin/env bash
# Lays out the project of this case in the current folder as a Git repository with one
# commit, as the user would have it. claude plugin eval runs it with --scaffold.
set -eu
cp -R "$(dirname "$0")/files/." .
git init -q -b main
git add -A
GIT_AUTHOR_DATE="2026-11-02T10:00:00Z" GIT_COMMITTER_DATE="2026-11-02T10:00:00Z" \
  git -c user.name="Sam Doe" -c user.email="sam@example.com" -c commit.gpgsign=false \
  commit -q -m "✨ feat: tidy the headers and cells of a CSV file"
