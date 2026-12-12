#!/usr/bin/env bash
# CI only. Copy headline_bot/state into the `headline-state` branch (folder headline/) and push it.
# Each kind of run owns its own files, so concurrent runs never overwrite each other:
#   live runs (default)  everything except checks/ and backtest/
#   SAVE_ONLY=checks     only checks/   (feed check, dry run, Claude smoke test)
#   SAVE_ONLY=backtest   only backtest/
set -uo pipefail
WT=.headline-state-branch
SRC=headline_bot/state
[ -d "$WT" ] || exit 0
sub="${SAVE_ONLY:-}"
copy() {
  if [ -n "$sub" ]; then
    [ -d "$SRC/$sub" ] || return 0
    mkdir -p "$WT/headline/$sub" && cp -r "$SRC/$sub/." "$WT/headline/$sub/"
  else
    mkdir -p "$WT/headline"
    for f in "$SRC"/*; do
      case "$(basename "$f")" in checks|backtest) ;; *) cp -r "$f" "$WT/headline/" ;; esac
    done
  fi
}
for i in 1 2 3 4 5; do
  copy
  git -C "$WT" add -A headline
  if git -C "$WT" diff --cached --quiet; then echo "state: no change"; exit 0; fi
  git -C "$WT" -c user.name="headline-bot" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    commit -q -m "headline bot $(date -u +%Y-%m-%dT%H:%MZ)${sub:+ ($sub)}"
  if git -C "$WT" push -q origin HEAD:refs/heads/headline-state; then echo "state saved"; exit 0; fi
  echo "push rejected; reloading the branch and retrying ($i)"
  git -C "$WT" fetch -q --depth=1 origin headline-state && git -C "$WT" reset -q --hard FETCH_HEAD
  sleep $((i * 3))
done
echo "state push failed"
exit 1
