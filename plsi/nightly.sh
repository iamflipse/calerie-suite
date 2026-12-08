#!/bin/bash
# Runs PLSI's nightly pass for every real profile (the synthetic demo is skipped).
cd "$(dirname "$(readlink -f "$0")")" || exit 1
sqlite3 data/vault.sqlite "select name from profiles where name not like 'Demo%'" | while IFS= read -r name; do
  echo "== $(date -Is) $name"
  /usr/bin/python3 -m plsi.cli nightly --profile "$name"
done
