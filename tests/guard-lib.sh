#!/bin/sh
# Shared setup for the guard tests: makes a throwaway git repo holding copies of .githooks and .gitignore and cds into it.
# Session 00 made it so the guard tests never touch the real working tree; the repo is deleted on exit.
# Source it from a test with: . "$(dirname "$0")/guard-lib.sh"
src=$(cd "$(dirname "$0")/.." && pwd) || exit 1
work=$(mktemp -d "${TMPDIR:-/tmp}/b2p-guard.XXXXXX") || exit 1
trap 'rm -rf "$work"' EXIT
cp -R "$src/.githooks" "$work/.githooks" && cp "$src/.gitignore" "$work/.gitignore" || exit 1
cd "$work" || exit 1
git init -q . || exit 1
git config user.email guard-test@example.invalid
git config user.name guard-test
