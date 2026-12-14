#!/usr/bin/env bash
# CI only. Copy oil_model/state/bt/answers into the `oil-model-state` branch (folder oil/answers/) and push it.
set -uo pipefail
WT=.oil-model-state-branch
SRC=oil_model/state/bt/answers
[ -d "$WT" ] || exit 0
for i in 1 2 3 4 5; do
  mkdir -p "$WT/oil/answers"
  cp -r "$SRC/." "$WT/oil/answers/"
  git -C "$WT" add -A oil
  if git -C "$WT" diff --cached --quiet; then echo "state: no change"; exit 0; fi
  git -C "$WT" -c user.name="oil-model-backtest" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    commit -q -m "oil model backtest answers $(date -u +%Y-%m-%dT%H:%MZ)"
  if git -C "$WT" push -q origin HEAD:refs/heads/oil-model-state; then echo "state saved"; exit 0; fi
  echo "push rejected; reloading the branch and retrying ($i)"
  git -C "$WT" fetch -q --depth=1 origin oil-model-state && git -C "$WT" reset -q --hard FETCH_HEAD
  sleep $((i * 3))
done
echo "state push failed"
exit 1
