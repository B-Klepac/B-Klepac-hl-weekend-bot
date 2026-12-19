#!/usr/bin/env bash
# CI only. Check out this bot's state branch `headline-priced-state` into a git worktree (creating the branch on first use)
# and copy its priced/ folder to headline_priced/state, where the bot reads and writes.
set -euo pipefail
WT=.headline-priced-state-branch
BR=headline-priced-state
if git ls-remote --exit-code --heads origin "$BR" >/dev/null; then
  git fetch -q --depth=1 origin "$BR"
  git worktree add -q --detach "$WT" FETCH_HEAD
else
  git worktree add -q --detach "$WT"
  git -C "$WT" checkout -q --orphan "$BR"
  git -C "$WT" rm -rf -q --ignore-unmatch .
fi
mkdir -p "$WT/priced" headline_priced/state
cp -r "$WT/priced/." headline_priced/state/
echo "loaded state: $(ls headline_priced/state | tr '\n' ' ')"
