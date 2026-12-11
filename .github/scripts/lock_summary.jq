# The package changes between two package-lock.json files (lockfileVersion 2 or 3: the .packages map), for the AI review (#802).
#   jq -r -n --slurpfile b <base lock> --slurpfile h <head lock> --argjson cap 300 -f .github/scripts/lock_summary.jq
# One line per added, removed or changed package: "name old -> new". Flagged, and always listed in full: a resolved URL that changed to a host
# other than registry.npmjs.org, and an integrity hash that changed while the version did not. The unflagged lines stop at $cap; the rest are counted.
# tests/unit/test_review_decision.py holds a Python copy of this rule and runs this file on fixtures where jq is installed.

# (Not "label": that is a jq keyword, `label $name | ...`, and jq refuses it as a function name.)
def package_name: if . == "" then "(root)" else sub("^node_modules/"; "") end;

def flags($o; $n):
  [ (if $n != null and ($n.resolved // null) != null and $n.resolved != ($o.resolved // null)
        and ($n.resolved | startswith("https://registry.npmjs.org/") | not)
     then "resolved off registry.npmjs.org: \($n.resolved)" else empty end),
    (if $o != null and $n != null and $o.version == $n.version and $o.integrity != $n.integrity
     then "integrity changed without a version change" else empty end) ];

($b[0].packages // {}) as $old | ($h[0].packages // {}) as $new
| [ ([$old, $new | keys[]] | unique)[] as $k
    | select($old[$k] != $new[$k])
    | flags($old[$k]; $new[$k]) as $f
    | { flagged: ($f | length > 0),
        line: ("\($k | package_name) \($old[$k].version // "(none)") -> \($new[$k].version // "(none)")"
               + (if ($f | length) > 0 then "  FLAGGED: " + ($f | join("; ")) else "" end)) } ]
| map(select(.flagged)) as $fl | map(select(.flagged | not)) as $un
| "\(length) packages added, removed or changed; \($fl | length) flagged",
  ($fl[] | .line),
  ($un[:$cap][] | .line),
  (if ($un | length) > $cap then "[\(($un | length) - $cap) more unflagged changes left out]" else empty end)
