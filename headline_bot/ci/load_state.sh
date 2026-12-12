#!/usr/bin/env bash
# CI only. Check out the `headline-state` branch into a git worktree (creating the branch on first use)
# and copy its headline/ folder to headline_bot/state, where the bot reads and writes.
set -euo pipefail
WT=.headline-state-branch
BR=headline-state
if git ls-remote --exit-code --heads origin "$BR" >/dev/null; then
  git fetch -q --depth=1 origin "$BR"
  git worktree add -q --detach "$WT" FETCH_HEAD
else
  git worktree add -q --detach "$WT"
  git -C "$WT" checkout -q --orphan "$BR"
  git -C "$WT" rm -rf -q --ignore-unmatch .
fi
mkdir -p "$WT/headline" headline_bot/state
cp -r "$WT/headline/." headline_bot/state/
echo "loaded state: $(ls headline_bot/state | tr '\n' ' ')"
