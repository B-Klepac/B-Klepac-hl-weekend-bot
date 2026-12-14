#!/usr/bin/env bash
# CI only. Check out the backtest's state branch `oil-model-state` into a git worktree (creating the branch on first use)
# and copy its oil/answers/ folder to oil_model/state/bt/answers, where the backtest reads and writes.
set -euo pipefail
WT=.oil-model-state-branch
BR=oil-model-state
if git ls-remote --exit-code --heads origin "$BR" >/dev/null; then
  git fetch -q --depth=1 origin "$BR"
  git worktree add -q --detach "$WT" FETCH_HEAD
else
  git worktree add -q --detach "$WT"
  git -C "$WT" checkout -q --orphan "$BR"
  git -C "$WT" rm -rf -q --ignore-unmatch .
fi
mkdir -p "$WT/oil/answers" oil_model/state/bt/answers
cp -r "$WT/oil/answers/." oil_model/state/bt/answers/
echo "loaded answers: $(ls oil_model/state/bt/answers | tr '\n' ' ')"
