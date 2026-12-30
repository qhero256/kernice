#!/bin/sh
# All the tests, each class on its own and a few at the same time: with all of them at once, a PC in use has no time to answer.
cd "$(dirname "$0")" || exit 1
out=$(mktemp -d) bad=0
mkdir "$out/tmp" && export TMPDIR="$out/tmp"      # what the tests leave goes away with it
all=$(for f in test_*.py; do sed -n "s/^class \\([A-Za-z0-9]*\\)(.*unittest.TestCase).*/${f%.py}.\\1/p; s/^class \\([A-Za-z0-9]*\\)(Case).*/${f%.py}.\\1/p" "$f"; done | grep -v '\.Case$')
echo "$all" | xargs -P "${JOBS:-12}" -I{} sh -c '"$0" -B -m unittest "$2" > "$1/$2" 2>&1 < /dev/null; echo $? > "$1/$2.end"' "${PYTHON:-python3}" "$out" {}
for x in $all; do
  if [ "$(cat "$out/$x.end")" = 0 ]; then echo "ok $x $(grep '^Ran' "$out/$x")"; else bad=1; echo "FAILED $x"; cat "$out/$x"; fi
done
rm -r "$out"
exit $bad
