#!/usr/bin/env bash
# Commit one folder from a workflow, if anything in it changed. Usage: commit.sh FOLDER MESSAGE
set -euo pipefail
[ -d "$1" ] || exit 0
git add -- "$1"
git diff --cached --quiet && exit 0
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git commit -m "$2"
git pull --rebase origin "$GITHUB_REF_NAME"
git push origin "HEAD:$GITHUB_REF_NAME"
