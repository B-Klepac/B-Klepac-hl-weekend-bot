#!/usr/bin/env bash
# CI only. Copy the headline bot's readings (decisions.jsonl) and state from its `headline-state` branch into
# headline_priced/state/source/. Read-only: this bot never writes to headline-state. Fetches only when the branch moved.
set -uo pipefail
DST=headline_priced/state/source
REF=refs/remotes/origin/headline-state-readonly
mkdir -p "$DST"
head=$(git ls-remote origin refs/heads/headline-state 2>/dev/null | cut -f1)
[ -n "$head" ] || { echo "readings: headline-state not found"; exit 0; }
[ "$head" = "$(cat "$DST/.head" 2>/dev/null)" ] && exit 0
git fetch -q --depth=1 origin "+refs/heads/headline-state:$REF" || { echo "readings: fetch failed"; exit 0; }
for f in decisions.jsonl state.json; do
  if git cat-file -e "$REF:headline/$f" 2>/dev/null; then
    git show "$REF:headline/$f" > "$DST/$f.tmp" && mv "$DST/$f.tmp" "$DST/$f"
  fi
done
echo "$head" > "$DST/.head"
echo "readings: $(wc -l < "$DST/decisions.jsonl" 2>/dev/null || echo 0) lines at ${head:0:7}"
