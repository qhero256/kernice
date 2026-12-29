#!/bin/sh
# All the tests, each class on its own and at the same time.
cd "$(dirname "$0")" || exit 1
py=${PYTHON:-python3} out=$(mktemp -d) all=""
mkdir "$out/tmp" && export TMPDIR="$out/tmp"      # what the tests leave goes away with it
for c in $(for f in test_*.py; do sed -n "s/^class \\([A-Za-z0-9]*\\)(.*unittest.TestCase).*/${f%.py}.\\1/p; s/^class \\([A-Za-z0-9]*\\)(Case).*/${f%.py}.\\1/p" "$f"; done | grep -v '\.Case$'); do
  "$py" -B -m unittest "$c" > "$out/$c" 2>&1 &
  all="$all $!:$c"
done
bad=0
for x in $all; do
  if wait "${x%%:*}"; then echo "ok ${x#*:} $(grep '^Ran' "$out/${x#*:}")"; else bad=1; echo "FAILED ${x#*:}"; cat "$out/${x#*:}"; fi
done
rm -r "$out"
exit $bad
