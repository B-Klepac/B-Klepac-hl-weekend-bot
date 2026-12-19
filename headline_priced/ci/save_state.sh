#!/usr/bin/env bash
# CI only. Copy headline_priced/state into the `headline-priced-state` branch (folder priced/) and push it.
# Each kind of run owns its own files, so concurrent runs never overwrite each other:
#   live runs (default)    everything except checks/, backtest/ and source/ (source/ is a read-only copy of the headline bot's readings)
#   SAVE_ONLY=checks       only checks/   (price check test, model list)
#   SAVE_ONLY=backtest     only backtest/
set -uo pipefail
WT=.headline-priced-state-branch
SRC=headline_priced/state
[ -d "$WT" ] || exit 0
sub="${SAVE_ONLY:-}"
copy() {
  if [ -n "$sub" ]; then
    [ -d "$SRC/$sub" ] && mkdir -p "$WT/priced/$sub" && cp -r "$SRC/$sub/." "$WT/priced/$sub/"
  else
    mkdir -p "$WT/priced"
    for f in "$SRC"/*; do
      [ -e "$f" ] || continue
      case "$(basename "$f")" in checks|backtest|source) ;; *) cp -r "$f" "$WT/priced/" ;; esac
    done
  fi
}
for i in 1 2 3 4 5; do
  copy
  git -C "$WT" add -A priced
  if git -C "$WT" diff --cached --quiet; then echo "state: no change"; exit 0; fi
  git -C "$WT" -c user.name="headline-priced-bot" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    commit -q -m "price-aware headline bot $(date -u +%Y-%m-%dT%H:%MZ)${sub:+ ($sub)}"
  if git -C "$WT" push -q origin HEAD:refs/heads/headline-priced-state; then echo "state saved"; exit 0; fi
  echo "push rejected; reloading the branch and retrying ($i)"
  git -C "$WT" fetch -q --depth=1 origin headline-priced-state && git -C "$WT" reset -q --hard FETCH_HEAD
  sleep $((i * 3))
done
echo "state push failed"
exit 1
