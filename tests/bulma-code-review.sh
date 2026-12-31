#!/usr/bin/env bash
# Spec-first, patch bind, and high-risk critic. No network.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SKILL="$ROOT/skills/bulma-code-review"
BIND="$SKILL/scripts/bind-findings.py"
RISK="$SKILL/scripts/classify-risk.py"
REVIEWER="$ROOT/skills/bulma-reviewer"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok() { echo "ok  $*"; }

[[ -f "$BIND" ]] || fail "missing $BIND"
[[ -f "$RISK" ]] || fail "missing $RISK"
[[ -f "$SKILL/nodes/critic.md" ]] || fail "missing nodes/critic.md"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/bulma-cr.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

assert_json() {
  local file="$1"
  local expr="$2"
  python3 - "$file" "$expr" <<'PY' || fail "json check: $expr ($file)"
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
if not eval(sys.argv[2], {"d": data}):
    raise SystemExit(1)
PY
}

# --- classify-risk ---

assert_risk() {
  local want="$1"
  shift
  local got
  got="$(python3 "$RISK" "$@")"
  [[ "$got" == "$want" ]] || fail "classify-risk: want $want got $got ($*)"
}

assert_risk high src/auth/login.ts
assert_risk high src/db/migrations/001_init.sql
assert_risk high apps/api/src/billing/invoice.ts
assert_risk high src/sessionStorage.ts
assert_risk high .github/workflows/build.yml
assert_risk high terraform/environments/dev/main.tf
assert_risk high src/seatLimits.ts
assert_risk low src/author/page.tsx
assert_risk low src/components/Button.tsx
assert_risk low README.md

python3 "$RISK" --files-from /dev/null >"$TMP/empty.txt" || true
[[ "$(python3 "$RISK")" == "low" ]] || fail "classify-risk: no files should be low"

cat >"$TMP/FILES.txt" <<'EOF'
src/components/Button.tsx
src/author/page.tsx
EOF
assert_risk low --files-from "$TMP/FILES.txt"

cat >"$TMP/raw.patch" <<'EOF'
diff --git a/src/db.ts b/src/db.ts
--- a/src/db.ts
+++ b/src/db.ts
@@ -1,3 +1,4 @@
 export const db = {}
+  await prisma.$queryRaw`SELECT 1`
EOF
assert_risk high --files-from "$TMP/FILES.txt" --patch "$TMP/raw.patch"
assert_risk high docs/openapi.yaml
assert_risk high prisma/schema.prisma
assert_risk high src/sync/mutex.ts
assert_risk high --files-from "$TMP/FILES.txt" --churn 3000
assert_risk high --files-from "$TMP/FILES.txt" --changed-files 30
assert_risk low --files-from "$TMP/FILES.txt" --churn 10 --changed-files 2

cat >"$TMP/comment.patch" <<'EOF'
diff --git a/src/db.ts b/src/db.ts
--- a/src/db.ts
+++ b/src/db.ts
@@ -1,3 +1,3 @@
-  await prisma.$queryRaw`SELECT 1`
+  await prisma.user.findMany()
EOF
assert_risk low --files-from "$TMP/FILES.txt" --patch "$TMP/comment.patch"
ok classify-risk

python3 "$RISK" --human-signoff \
  .github/workflows/build.yml terraform/dev/main.tf infra/main.tf.json \
  src/auth/login.ts src/billing/plan.ts src/seatLimits.ts src/secrets.ts \
  .env.production keys/deploy.pem src/author/page.tsx src/secretary.ts \
  src/components/Button.tsx prisma/schema.prisma >"$TMP/human.json"
assert_json "$TMP/human.json" "len(d) == 9 and 'src/seatLimits.ts' in d and 'src/author/page.tsx' not in d and 'prisma/schema.prisma' not in d"
python3 "$RISK" --human-signoff --files-from "$TMP/FILES.txt" >"$TMP/no-human.json"
assert_json "$TMP/no-human.json" "d == []"
python3 "$RISK" --human-signoff infra/stack.yaml scripts/ci/apply-amplify-custom-rules.mjs \
  .github/actions/setup/action.yml Dockerfile amplify.yml .npmrc bunfig.toml apps/web/package.json \
  src/jobs/tasks/provider-subscription-reconcile.ts \
  src/services/identity-provider/oidc/oidc-saml-idp.service.ts \
  src/roles/guard.ts src/acl.ts >"$TMP/deploy-human.json"
assert_json "$TMP/deploy-human.json" "len(d) == 12"
python3 "$RISK" --human-signoff src/features/certification/CredentialCard.tsx \
  src/seats/__snapshots__/SeatPicker.test.tsx.snap e2e/seat-picker.png src/useAccessibility.ts >"$TMP/over.json"
assert_json "$TMP/over.json" "d == []"
cat >"$TMP/signoff.patch" <<'EOF'
diff --git a/src/a.ts b/src/a.ts
--- a/src/a.ts
+++ b/src/a.ts
@@ -1 +1,2 @@
+const key = process.env.AWS_SECRET_ACCESS_KEY
diff --git a/ci/x.yml b/ci/x.yml
--- a/ci/x.yml
+++ b/ci/x.yml
@@ -1 +1,3 @@
+      - uses: actions/checkout@v4
+      - uses: actions/setup-node@0123456789abcdef0123456789abcdef01234567
diff --git a/src/ok.ts b/src/ok.ts
--- a/src/ok.ts
+++ b/src/ok.ts
@@ -1 +1,2 @@
+const x = 1
EOF
python3 "$RISK" --human-signoff --patch "$TMP/signoff.patch" --author 'renovate[bot]' --author-type Bot \
  src/ok.ts >"$TMP/lines.json"
assert_json "$TMP/lines.json" "d == ['src/a.ts', 'ci/x.yml', 'author:renovate[bot]']"
ok human-signoff-paths

# --- bind-findings ---

cat >"$TMP/sample.diff" <<'EOF'
diff --git a/src/x.ts b/src/x.ts
--- a/src/x.ts
+++ b/src/x.ts
@@ -40,6 +40,8 @@ export function retry() {
   const attempts = 1
   const cap = 3
+  fire(attempts)
   return attempts
 }
EOF

cat >"$TMP/findings.json" <<'EOF'
[
  {"severity":"blocker","path":"src/x.ts","line":42,"in_diff":true,"title":"in hunk"},
  {"severity":"major","path":"src/x.ts","line":99,"in_diff":true,"title":"outside hunk"},
  {"severity":"major","path":"src/y.ts","line":1,"in_diff":true,"title":"wrong file"},
  {"severity":"nit","path":"src/x.ts","line":42,"in_diff":false,"title":"flagged false"},
  {"severity":"major","path":"src/x.ts","title":"no line"}
]
EOF

# Exit status of a command, stdout to $1, without tripping set -e.
status() { local out="$1" rc=0; shift; "$@" >"$out" || rc=$?; echo "$rc"; }

[[ "$(status "$TMP/bound.json" python3 "$BIND" --patch "$TMP/sample.diff" --findings "$TMP/findings.json")" == 3 ]] \
  || fail "bind: unplaced majors must exit 3"
assert_json "$TMP/bound.json" "len(d['kept']) == 1 and d['kept'][0]['title'] == 'in hunk'"
assert_json "$TMP/bound.json" "len(d['dropped']) == 4 and d['body'] == []"
ok bind-in-hunk

# A break in an unchanged file, caused by a changed hunk, lands in body and exits 3.
cat >"$TMP/caused.json" <<'EOF'
[{"severity":"blocker","path":"src/caller.test.ts","line":12,"in_diff":false,
  "cause_path":"src/x.ts","cause_line":42,"title":"caller breaks"}]
EOF
[[ "$(status "$TMP/caused-bound.json" python3 "$BIND" --patch "$TMP/sample.diff" --findings "$TMP/caused.json")" == 3 ]] \
  || fail "bind: body blocker must exit 3"
assert_json "$TMP/caused-bound.json" "len(d['body']) == 1 and d['dropped'] == [] and d['kept'] == []"
cat >"$TMP/pre.json" <<'EOF'
[{"severity":"major","path":"src/old.ts","line":3,"in_diff":false,"pre_existing":true,"title":"old debt"},
 {"severity":"nit","path":"src/old.ts","line":4,"in_diff":false,"title":"old nit"}]
EOF
[[ "$(status "$TMP/pre-bound.json" python3 "$BIND" --patch "$TMP/sample.diff" --findings "$TMP/pre.json")" == 0 ]] \
  || fail "bind: pre-existing majors and nits must exit 0"
ok bind-body-bucket

cat >"$TMP/carry.json" <<'EOF'
[{"severity":"blocker","path":"src/old.ts","line":10,"title":"carried"}]
EOF
python3 "$BIND" --patch "$TMP/sample.diff" --findings "$TMP/carry.json" \
  --allow-path src/old.ts >"$TMP/carry-bound.json"
assert_json "$TMP/carry-bound.json" "len(d['kept']) == 1"
[[ "$(status "$TMP/carry-drop.json" python3 "$BIND" --patch "$TMP/sample.diff" --findings "$TMP/carry.json")" == 3 ]] \
  || fail "bind: unplaced carried blocker must exit 3"
assert_json "$TMP/carry-drop.json" "len(d['kept']) == 0"
ok bind-allow-path

cat >"$TMP/wrap.json" <<'EOF'
{"findings":[{"severity":"blocker","path":"src/x.ts","line":"42","in_diff":true,"title":"str line"}]}
EOF
python3 "$BIND" --patch "$TMP/sample.diff" --findings "$TMP/wrap.json" >"$TMP/wrap-bound.json"
assert_json "$TMP/wrap-bound.json" "len(d['kept']) == 1"
ok bind-wrapper

# Required acceptance evidence has a source, not a fabricated code location.
cat >"$TMP/acceptance.json" <<'EOF'
[{"severity":"medium","axis":"spec","kind":"acceptance",
  "stage":"pre_merge","criterion":"Record three mutation-red runs in the PR body",
  "trigger":"No mutation-red runs are attached to this head.",
  "impact":"The mandatory mutation check is unverified.",
  "evidence_url":"https://example.com/ticket/123","title":"Missing mutation results"}]
EOF
[[ "$(status "$TMP/acceptance-bound.json" python3 "$BIND" --patch "$TMP/sample.diff" --findings "$TMP/acceptance.json")" == 3 ]] \
  || fail "bind: acceptance medium must survive as a body finding"
assert_json "$TMP/acceptance-bound.json" "len(d['body']) == 1 and d['kept'] == [] and d['dropped'] == []"
python3 - "$TMP/acceptance.json" <<'PY'
import json, sys
path = sys.argv[1]
finding = json.load(open(path))[0]
del finding['criterion']
json.dump([finding], open(path, 'w'))
PY
[[ "$(status "$TMP/unproven-bound.json" python3 "$BIND" --patch "$TMP/sample.diff" --findings "$TMP/acceptance.json")" == 3 ]] \
  || fail "bind: malformed acceptance medium must not disappear"
assert_json "$TMP/unproven-bound.json" "d['body'] == [] and len(d['dropped']) == 1"
ok bind-acceptance-medium

# --- gate ---

GATE="$SKILL/scripts/gate.py"
[[ -f "$GATE" ]] || fail "missing $GATE"
HEAD=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
EV="$TMP/ev"
mkdir -p "$EV"

reset_evidence() {
  echo '[[]]' >"$EV/reviews.json"
  echo '[[]]' >"$EV/comments.json"
  echo '[[]]' >"$EV/timeline.json"
  echo '[{"data":{"repository":{"pullRequest":{"reviewThreads":{"nodes":[]}}}}}]' >"$EV/threads.json"
  cat >"$EV/actions.json" <<EOF
{"head":"$HEAD","error":null,"runs":[{"databaseId":1,"name":"CI","status":"completed","conclusion":"success","workflowName":"CI","jobs":[{"name":"build-and-test","status":"completed","conclusion":"success"}]}]}
EOF
  echo "{\"head\":\"$HEAD\",\"state\":\"SUCCESS\",\"error\":null}" >"$EV/rollup.json"
  echo '[[]]' >"$EV/statuses.json"
  rm -f "$EV/review-context.json" "$EV/inline.json"
  rm -f "$EV/snapshot.json"
  printf '{"head":"%s","no_behavior_change":"Only the wording of a contributor guide changed."}\n' "$HEAD" \
    >"$EV/behavior-checks.json"
  echo '[]' >"$EV/signoff.json"
  echo '{"kept":[],"body":[],"dropped":[]}' >"$EV/bound.json"
}

write_payload() {
  python3 - "$EV/payload.json" "$1" "$HEAD" "$2" <<'PY'
import json, sys
path, event, head, marker = sys.argv[1:]
body = f"""## Approved: o/r#1

| | |
|---|---|
| Model | test-model |
| Reviewed head | {head} |
| Pass | deep |
| CI | green on {head} |
| Review context | clear |
| Coverage | 3 of 3 changed files |

<!-- bulma-review: v=1 {marker} sha={head} preflight=1 policy=2 -->
"""
json.dump({"commit_id": head, "event": event, "body": body, "comments": []}, open(path, "w"))
PY
}

write_change_request() {
  local severity=${2:-major} counts="blockers=0 majors=1"
  [[ "$severity" != blocker ]] || counts="blockers=1 majors=0"
  write_payload REQUEST_CHANGES "${1:-pass=deep risk=low critic=skip} $counts mediums=0 reason=- open=src/a.ts:2:repeat-write"
  python3 - "$EV/bound.json" "$EV/payload.json" "$severity" <<'PY'
import json, sys
ledger_path, payload_path, severity = sys.argv[1:]
finding = {"severity": severity, "title": "Retry repeats the write",
           "trigger": "Retry a write after an acknowledged timeout.",
           "impact": "The first and second attempts both persist."}
json.dump({"kept": [finding], "body": [], "dropped": []}, open(ledger_path, "w"))
payload = json.load(open(payload_path))
payload["body"] += "\n1. **Retry repeats the write**. Keep the original result.\n"
json.dump(payload, open(payload_path, "w"))
PY
}

write_acceptance() {
  local event=$1 stage=$2 reason=${3:--}
  write_payload "$event" "pass=deep risk=low critic=skip blockers=0 majors=0 mediums=1 reason=$reason open=acceptance:mutation-results"
  python3 - "$EV/bound.json" "$EV/payload.json" "$TMP/acceptance-bound.json" "$stage" <<'PY'
import json, sys
ledger_path, payload_path, source, stage = sys.argv[1:]
ledger = json.load(open(source))
finding = ledger["body"][0]
finding["stage"] = stage
json.dump(ledger, open(ledger_path, "w"))
payload = json.load(open(payload_path))
if stage == "pre_merge":
    payload["body"] = payload["body"].replace(
        "| Coverage | 3 of 3 changed files |",
        "| Coverage | 3 of 3 changed files |\n| Merge guidance | Hold merge until the required results are recorded. |",
    )
payload["body"] += (
    f"\n### Mediums\n1. **{finding['title']}**. {finding['criterion']}. "
    f"{finding['trigger']} [Requirement]({finding['evidence_url']}).\n"
)
json.dump(payload, open(payload_path, "w"))
PY
}

defer_gate() {
  python3 - "$EV/payload.json" "$EV/defer.md" <<'PY'
import json, sys
from pathlib import Path
payload = json.loads(Path(sys.argv[1]).read_text())
Path(sys.argv[2]).write_text(payload["body"].replace("## Approved:", "## ⏸️ Deferred:"))
PY
  status "$TMP/gate.out" python3 "$GATE" --dir "$EV" --defer-body "$EV/defer.md" --me review-bot \
    --head "$HEAD" --ledger "$EV/bound.json"
}

gate() {
  status "$TMP/gate.out" python3 "$GATE" --dir "$EV" --payload "$EV/payload.json" --me review-bot \
    --head "$HEAD" --ledger "$EV/bound.json" "$@"
}

blocked_with() {
  [[ "$(gate)" == 1 ]] && grep -q "$1" "$TMP/gate.out"
}

CLEAN="pass=deep blockers=0 majors=0 reason=- open=- risk=low critic=skip"

reset_evidence; write_payload APPROVE "$CLEAN"
[[ "$(gate)" == 0 ]] || fail "gate: clean approve must pass ($(cat "$TMP/gate.out"))"

reset_evidence; write_acceptance APPROVE post_deploy
[[ "$(gate)" == 0 ]] || fail "gate: post-deploy Medium must allow APPROVE ($(cat "$TMP/gate.out"))"
reset_evidence; write_acceptance APPROVE pre_merge
[[ "$(gate)" == 0 ]] || fail "gate: pre-merge Medium must allow APPROVE with merge guidance ($(cat "$TMP/gate.out"))"
python3 - "$EV/payload.json" <<'PY'
import json, sys
path = sys.argv[1]
payload = json.load(open(path))
payload["body"] = payload["body"].replace("Hold merge until", "Ready to merge once")
json.dump(payload, open(path, "w"))
PY
blocked_with 'Merge guidance must start' || fail "gate: approval must state the merge hold explicitly"
reset_evidence; write_acceptance DEFER pre_merge acceptance_pending
[[ "$(defer_gate)" == 1 ]] || fail "gate: acceptance-only deferral must exit 1"
grep -q 'acceptance_pending is not a DEFER reason' "$TMP/gate.out" \
  || fail "gate: acceptance-only deferral must be rejected ($(cat "$TMP/gate.out"))"
reset_evidence; write_acceptance APPROVE unknown
blocked_with 'acceptance finding needs a requirement, source, missing evidence and stage' \
  || fail "gate: acceptance stage must be verified, including carried legacy findings"
reset_evidence; write_acceptance REQUEST_CHANGES pre_merge
blocked_with 'REQUEST_CHANGES needs a proven blocker or major' \
  || fail "gate: Medium-only must not authorize REQUEST_CHANGES"

# Replay the publication decision for a completed batched review: green CI,
# three Mediums, three missing browser scenarios, and an explicit merge hold.
reset_evidence
write_payload APPROVE 'pass=deep risk=high critic=ran blockers=0 majors=0 mediums=3 reason=- open=acceptance:browser-scenarios|src/a.ts:2:audit-timing|src/b.ts:2:stale-link'
python3 - "$EV" "$HEAD" <<'PY'
import json, sys
from pathlib import Path

root = Path(sys.argv[1])
head = sys.argv[2]
acceptance = {
    "severity": "medium", "axis": "spec", "kind": "acceptance", "stage": "pre_merge",
    "title": "Browser acceptance results are missing",
    "criterion": "Confirm the three acceptance scenarios in a browser before merge",
    "trigger": "No browser result or accepted waiver is recorded for the reviewed head.",
    "evidence_url": "https://example.com/pull/1",
}
mediums = [acceptance, {"severity": "medium", "title": "Audit entry precedes admission"},
           {"severity": "medium", "title": "Rename retains a stale link"}]
(root / "bound.json").write_text(json.dumps({"kept": mediums[1:], "body": [acceptance], "dropped": []}))
path = root / "payload.json"
payload = json.loads(path.read_text())
payload["body"] = payload["body"].replace("| Pass | deep |", "| Pass | deep, batched (8 batches) |")
payload["body"] = payload["body"].replace(
    "| Coverage | 3 of 3 changed files |",
    "| Coverage | 79 of 79 files, 166 of 166 hunks |\n"
    "| Acceptance | 0 done · 3 missing |\n"
    "| Merge guidance | Hold merge until the browser results or an accepted waiver are recorded. |",
)
payload["body"] += (
    f"\n### Mediums\n1. **{acceptance['title']}**. {acceptance['criterion']}. "
    f"{acceptance['trigger']} [Requirement]({acceptance['evidence_url']}).\n"
    f"2. **{mediums[1]['title']}**. Write it after admission.\n"
    f"3. **{mediums[2]['title']}**. Clear the link on rename.\n"
    "\n<details><summary>Nits</summary>\n\n- Check the alert wording.\n\n</details>\n"
)
path.write_text(json.dumps(payload))
(root / "behavior-checks.json").write_text(json.dumps({"head": head, "checks": {
    "transitions": {"cases": [{"input": "Admission rejects a create request", "expected": "No allowed audit",
                               "observed": "Allowed audit already written", "evidence": ["src/a.ts:2"],
                               "outcome": "finding", "finding_title": mediums[1]["title"]}]},
    "overlap": {"not_applicable": "The cases do not depend on overlapping operations."},
    "related_paths": {"cases": [{"input": "Rename through the review panel", "expected": "Link cleared",
                                 "observed": "Stale link retained", "evidence": ["src/b.ts:2"],
                                 "outcome": "finding", "finding_title": mediums[2]["title"]}]},
}}))
PY
[[ "$(gate)" == 0 ]] || fail "gate: completed review with a browser acceptance hold must approve ($(cat "$TMP/gate.out"))"
ok gate-completed-review-with-browser-acceptance-hold

for severity in major blocker; do
  reset_evidence; write_change_request 'pass=deep risk=low critic=skip' "$severity"
  [[ "$(gate)" == 0 ]] || fail "gate: proven $severity must authorize REQUEST_CHANGES ($(cat "$TMP/gate.out"))"
  python3 - "$EV/bound.json" <<'PY'
import json, sys
path = sys.argv[1]
ledger = json.load(open(path))
del ledger["kept"][0]["impact"]
json.dump(ledger, open(path, "w"))
PY
  blocked_with 'blocking finding needs a concrete trigger and demonstrated impact' \
    || fail "gate: $severity needs demonstrated impact"
done

reset_evidence; write_acceptance APPROVE post_deploy
python3 - "$EV/payload.json" <<'PY'
import json, sys
path = sys.argv[1]
payload = json.load(open(path))
payload["body"] = payload["body"].split("### Mediums")[0]
json.dump(payload, open(path, "w"))
PY
blocked_with 'tracked finding missing from review body' || fail "gate: approval omitted a Medium finding"
reset_evidence; write_payload APPROVE "pass=deep blockers=0 majors=0 mediums=1 reason=- open=- risk=low critic=skip"
blocked_with 'severity counts do not match' || fail "gate: marker must agree with ledger"
reset_evidence; write_payload APPROVE "$CLEAN"
echo '{"kept":[{"severity":"nit","title":"Optional validation evidence"}],"body":[],"dropped":[]}' >"$EV/bound.json"
[[ "$(gate)" == 0 ]] || fail "gate: optional evidence nit must allow APPROVE"
ok gate-medium-and-nit

python3 - "$GATE" "$HEAD" <<'PY'
import runpy
import sys

gate_path, head = sys.argv[1:]
gate = runpy.run_path(gate_path)
review = {
    "user": {"login": "review-bot"}, "state": "CHANGES_REQUESTED",
    "html_url": "https://example.com/review", "commit_id": head, "id": 1,
    "body": (f"<!-- bulma-review: v=1 pass=deep sha={head} preflight=1 "
             "blockers=0 majors=0 mediums=1 open=acceptance:missing-proof -->"),
}
sources = {"reviews": [[review]], "comments": [[]]}
reuse = gate["same_head_verdict"]
assert reuse(sources, "review-bot", head) is None
assert gate["prior_code_review"](sources, "review-bot")["open"] == "acceptance:missing-proof"
review["body"] = review["body"].replace("preflight=1", "preflight=1 policy=2")
assert reuse(sources, "review-bot", head) is None
review["state"] = "APPROVED"
assert reuse(sources, "review-bot", head) == review["html_url"]
review["state"] = "CHANGES_REQUESTED"
review["body"] = review["body"].replace("majors=0 mediums=1", "majors=1 mediums=0").replace(
    "acceptance:missing-proof", "src/a.ts:2:retry")
assert reuse(sources, "review-bot", head) == review["html_url"]
sources["reviews"][0].append({**review, "id": 2, "state": "DISMISSED"})
assert reuse(sources, "review-bot", head) is None
PY
ok gate-versioned-same-head-verdict

reset_evidence; write_payload APPROVE "$CLEAN"
cat >"$EV/reviews.json" <<EOF
[[{"id":5,"user":{"login":"alice","type":"User"},"state":"CHANGES_REQUESTED","submitted_at":"2026-10-19T10:00:00Z","commit_id":"$HEAD"}]]
EOF
{ [[ "$(gate)" == 4 ]] && grep -q 'REVIEW_PENDING DEFER reason=review_pending' "$TMP/gate.out" && grep -q 'open change request from alice' "$TMP/gate.out"; } \
  || fail "gate: open change request must defer, not comment ($(cat "$TMP/gate.out"))"
grep -q 'needs human' "$TMP/gate.out" && fail "gate: open change request must not ask for a person"
python3 - "$EV/payload.json" <<'PY'
import json, sys
p = json.load(open(sys.argv[1]))
p["body"] = p["body"].replace("| Review context | clear |", "| Review context | alice's review is pending |")
json.dump(p, open(sys.argv[1], "w"))
PY
[[ "$(gate)" == 4 ]] || fail "gate: pending row plus open change request must still defer ($(cat "$TMP/gate.out"))"

reset_evidence; write_payload APPROVE "$CLEAN"
cat >"$EV/reviews.json" <<EOF
[[{"id":5,"user":{"login":"alice","type":"User"},"state":"DISMISSED","submitted_at":"2026-10-19T10:00:00Z","commit_id":"$HEAD"}]]
EOF
cat >"$EV/timeline.json" <<'EOF'
[[{"event":"review_dismissed","actor":{"login":"author"},"created_at":"2026-10-19T11:00:00Z",
   "dismissed_review":{"state":"changes_requested","review_id":5}}]]
EOF
[[ "$(gate)" == 0 ]] || fail "gate: a dismissed change request is not open and must not block ($(cat "$TMP/gate.out"))"

write_thread() {
  python3 - "$EV/threads.json" "$1" "${2-alice}" "${3-false}" <<'PYTEST'
import json, sys
path, body, login, resolved = sys.argv[1:]
node = {"id": "T1", "isResolved": resolved == "true", "comments": {"nodes": [
    {"url": "u1", "author": {"login": login} if login else None, "body": body}
]}}
json.dump([{"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": [node]}}}}}],
          open(path, "w"))
PYTEST
}

context() {
  status "$TMP/context.out" python3 "$GATE" --context-only --dir "$EV" --me review-bot --head "$HEAD"
}

context_and_gate() {
  local expected=$1 label=$2
  [[ "$(context)" == "$expected" ]] || fail "$label: preflight ($(cat "$TMP/context.out"))"
  [[ "$(gate)" == "$expected" ]] || fail "$label: final gate ($(cat "$TMP/gate.out"))"
}

write_assessment() {
  python3 - "$TMP/context.out" "$EV/review-context.json" "$1" "$2" "$3" <<'PYTEST'
import json, sys
source, path, disposition, url, evidence = sys.argv[1:]
key = json.load(open(source))["evidence_key"]
json.dump({"evidence_key": key, disposition: {url: evidence}}, open(path, "w"))
PYTEST
}

# Canva embed replay: author approval withdrawn, only open thread is Low, no
# active change request or blocking findings, full deep coverage, green CI.
reset_evidence; write_payload APPROVE "pass=deep blockers=0 majors=0 mediums=0 reason=- open=- risk=low critic=skip"
cat >"$EV/reviews.json" <<EOF
[[{"id":8,"user":{"login":"alice","type":"User"},"state":"DISMISSED","submitted_at":"2026-10-19T10:00:00Z","commit_id":"$HEAD"}]]
EOF
write_thread '[Low] Can the CSP test assert the exact position of the pattern?'
python3 - "$EV/payload.json" <<'PYTEST'
import json, sys
path = sys.argv[1]
payload = json.load(open(path))
payload["body"] = payload["body"].replace("3 of 3 changed files", "13 of 13 changed files, 27 of 27 hunks")
payload["body"] = payload["body"].replace("| clear |", "| clear ([optional CSP test suggestion](u1)) |")
json.dump(payload, open(path, "w"))
PYTEST
context_and_gate 0 "Canva Low thread with approval withdrawn"

for note in '[Nit] Rename the helper' 'Suggestion: extract this helper' 'What is this helper for?' '[Medium](https://example.org) is the article'; do
  reset_evidence; write_payload APPROVE "$CLEAN"
  write_thread "$note" ""
  context_and_gate 0 "non-blocking thread: $note"
done

reset_evidence; write_payload APPROVE "$CLEAN"
write_thread '[Low] Optional naming suggestion'
cat >"$EV/reviews.json" <<EOF
[[{"id":9,"user":{"login":"alice"},"state":"CHANGES_REQUESTED","submitted_at":"2026-10-19T10:00:00Z","commit_id":"$HEAD"},
  {"id":10,"user":{"login":"alice"},"state":"COMMENTED","body":"This is optional now","submitted_at":"2026-10-19T11:00:00Z","commit_id":"$HEAD"}]]
EOF
context_and_gate 4 "active change request with Low thread and later comment"
grep -q 'open change request from alice' "$TMP/gate.out" || fail "gate: formal change request lost"

for severity in Major High Critical Blocker Blocking; do
  reset_evidence; write_payload APPROVE "$CLEAN"
  write_thread "**[$severity]** Retry drops the update after a timeout"
  context_and_gate 4 "$severity thread"
  grep -q 'blocking review concern: u1' "$TMP/gate.out" || fail "gate: missing concern link"
done
reset_evidence; write_payload APPROVE "$CLEAN"
write_thread '[Medium] Document the retry behavior'
context_and_gate 0 "open Medium thread"
write_thread '[Major] Retry drops the update' review-bot
context_and_gate 0 "own prior thread belongs to carry-forward"
write_thread '[Major] Retry drops the update' alice true
context_and_gate 0 "resolved Major thread"

reset_evidence; write_payload APPROVE "$CLEAN"
write_thread 'What preserves existing tenant data if this migration is rolled back?'
[[ "$(context)" == 0 ]] || fail "unlabeled question should need evidence"
write_assessment blocking u1 "The down migration drops the only column storing existing tenant IDs"
context_and_gate 4 "evidence-backed blocking question"
echo '[[{"id":111,"in_reply_to_id":110,"body":"I updated the migration"}]]' >"$EV/inline.json"
context_and_gate 5 "assessment stale after a reply"
write_assessment blocking u1 "Rollback still drops the source column before copying its values"
context_and_gate 4 "blocking question after refreshed assessment"

reset_evidence; write_payload APPROVE "$CLEAN"
write_thread '[Major] Retry drops the update after a timeout'
[[ "$(context)" == 4 ]] || fail "Major must block before resolution is verified"
write_assessment cleared u1 "Pinned head preserves the update, confirmed by the retry regression test"
context_and_gate 0 "independently verified clearance"
cat >"$EV/reviews.json" <<EOF
[[{"id":9,"user":{"login":"alice"},"state":"CHANGES_REQUESTED","submitted_at":"2026-10-19T10:00:00Z","commit_id":"$HEAD"}]]
EOF
[[ "$(context)" == 4 ]] || fail "formal change request survives stale assessment"
write_assessment cleared u1 "Pinned head preserves the update, confirmed by the retry regression test"
context_and_gate 4 "thread clearance cannot override formal change request"

reset_evidence; write_payload APPROVE "$CLEAN"
write_thread '[Major] Retry drops the update after a timeout'
cat >"$EV/reviews.json" <<EOF
[[{"id":8,"user":{"login":"alice","type":"User"},"state":"APPROVED","submitted_at":"2026-10-19T10:00:00Z","commit_id":"$HEAD"}]]
EOF
context_and_gate 0 "current-head approver's own Major thread"
write_thread '[Major] Retry drops the update after a timeout' bob
context_and_gate 4 "current-head approval cannot clear another reviewer's thread"
write_thread '[Major] Retry drops the update after a timeout'
cat >"$EV/reviews.json" <<'EOF'
[[{"id":8,"user":{"login":"alice","type":"User"},"state":"APPROVED","submitted_at":"2026-10-19T10:00:00Z","commit_id":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}]]
EOF
context_and_gate 4 "older approval cannot clear a Major thread"
ok shared-review-context

reset_evidence; write_payload APPROVE "$CLEAN"
echo '[[{"context":"AI QA","state":"failure","description":"FAIL: login fails","created_at":"2026-10-19T10:00:00Z"}]]' >"$EV/statuses.json"
[[ "$(gate)" == 0 ]] || fail "gate: AI QA FAIL status must not block ($(cat "$TMP/gate.out"))"
grep -q 'needs human' "$TMP/gate.out" && fail "gate: AI QA status must not ask for a person"

reset_evidence; write_payload APPROVE "$CLEAN"
echo '[[{"context":"AI QA","state":"success","description":"BLOCKED: env down","created_at":"2026-10-19T10:00:00Z"}]]' >"$EV/statuses.json"
[[ "$(gate)" == 0 ]] || fail "gate: AI QA BLOCKED must not block ($(cat "$TMP/gate.out"))"

reset_evidence; write_payload APPROVE "$CLEAN"
python3 - "$EV/actions.json" "$HEAD" <<'PY'
import json, sys
path, head = sys.argv[1:]
json.dump({"head": head, "error": None, "runs": [
    {"databaseId": 1, "name": "CI", "status": "completed", "conclusion": "success", "workflowName": "CI",
     "jobs": [{"name": "build-and-test", "status": "completed", "conclusion": "skipped"},
              {"name": "CodeRabbit", "status": "completed", "conclusion": "success"}]}
]}, open(path, "w"))
PY
blocked_with 'no successful build/test check' || fail "gate: skipped CI must block"
echo '{"scope":"out_of_scope","base":"feature/x"}' >"$EV/ci-scope.json"
[[ "$(gate)" == 0 ]] || fail "gate: CI out of scope for the base must not block ($(cat "$TMP/gate.out"))"
python3 - "$EV/actions.json" "$HEAD" <<'PY'
import json, sys
path, head = sys.argv[1:]
json.dump({"head": head, "error": None, "runs": [
    {"databaseId": 1, "name": "CI", "status": "completed", "conclusion": "failure", "workflowName": "CI",
     "jobs": [{"name": "build-and-test", "status": "completed", "conclusion": "failure"}]}
]}, open(path, "w"))
PY
blocked_with 'build/test check failure' || fail "gate: a failed check blocks even out of scope"
write_payload DEFER 'pass=none blockers=0 majors=0 mediums=0 reason=ci_red open=-'
[[ "$(defer_gate)" == 1 ]] || fail "gate: an Actions failure alone must not authorize a pre-review deferral"
cat >"$EV/snapshot.json" <<EOF
{"repo":"owner/repo","pr":9,"head":"$HEAD","base_ref":"release"}
EOF
cat >"$EV/rollup.json" <<EOF
{"repo":"owner/repo","pr":9,"head":"$HEAD","base_ref":"release","state":"FAILURE",
 "totalCount":1,"contexts":[{"id":"check","__typename":"CheckRun","name":"build-and-test",
                            "status":"COMPLETED","conclusion":"FAILURE","isRequired":true}]}
EOF
[[ "$(defer_gate)" == 0 ]] || fail "gate: a verified required failure must allow a pre-review deferral"
write_payload DEFER 'pass=none blockers=0 majors=0 mediums=0 reason=ci_unknown open=-'
[[ "$(defer_gate)" == 1 ]] || fail "gate: ci_unknown requires a completed review"
rm "$EV/snapshot.json"
echo '{"state":"SUCCESS"}' >"$EV/rollup.json"
echo '{"scope":"unknown"}' >"$EV/ci-scope.json"
write_payload APPROVE "$CLEAN"
python3 - "$EV/actions.json" "$HEAD" <<'PY'
import json, sys
path, head = sys.argv[1:]
json.dump({"head": head, "error": None, "runs": []}, open(path, "w"))
PY
blocked_with 'no successful build/test check' || fail "gate: unknown scope must block"
python3 - "$EV/actions.json" "$EV/rollup.json" "$HEAD" <<'PY'
import json, sys
actions, rollup, head = sys.argv[1:]
json.dump({"head": head, "error": "403", "runs": []}, open(actions, "w"))
json.dump({"head": head, "state": None, "error": "403"}, open(rollup, "w"))
PY
tooling_comment() {
  [[ "$(gate)" == 5 ]] && grep -q 'CI_UNKNOWN DEFER reason=ci_unknown' "$TMP/gate.out" && grep -q 'CI not verified (tooling)' "$TMP/gate.out" \
    && ! grep -q '^BLOCKED' "$TMP/gate.out"
}
tooling_comment || fail "gate: unreadable CI must defer ci_unknown, not approve or comment ($(cat "$TMP/gate.out"))"
echo "{\"head\":\"$HEAD\",\"state\":\"SUCCESS\",\"error\":null}" >"$EV/rollup.json"
tooling_comment || fail "gate: rollup success must not hide an Actions read failure ($(cat "$TMP/gate.out"))"
echo "{\"head\":\"$HEAD\",\"state\":\"FAILURE\",\"error\":null}" >"$EV/rollup.json"
blocked_with 'status check rollup FAILURE' || fail "gate: rollup failure must count when Actions cannot be read"
python3 - "$EV/actions.json" "$HEAD" <<'PY'
import json, sys
path, head = sys.argv[1:]
json.dump({"head": head, "error": None, "runs": [
    {"databaseId": 1, "name": "CI", "status": "completed", "conclusion": "success", "workflowName": "CI",
     "jobs": [{"name": "build-and-test", "status": "completed", "conclusion": "success"}]}
]}, open(path, "w"))
PY
blocked_with 'status check rollup FAILURE' || fail "gate: rollup failure must block a green Actions run"
rm -f "$EV/ci-scope.json"

reset_evidence; write_payload APPROVE "$CLEAN"
rm -f "$EV/signoff.json"
[[ "$(gate)" == 0 ]] || fail "gate: missing sensitive-path file must not block ($(cat "$TMP/gate.out"))"

reset_evidence; write_payload APPROVE "$CLEAN"
python3 - "$EV/payload.json" <<'PY'
import json, sys
p = json.load(open(sys.argv[1]))
p["body"] = "\n".join(l for l in p["body"].splitlines() if not l.startswith("| Coverage"))
json.dump(p, open(sys.argv[1], "w"))
PY
blocked_with 'template row missing: Coverage' || fail "gate: missing row must block"
[[ "$(status /dev/null python3 "$GATE" --dir "$EV" --payload "$EV/payload.json" --me review-bot --head "$HEAD")" == 1 ]] \
  || fail "gate: missing row must block payloads without approval evidence too"

for event in APPROVE REQUEST_CHANGES; do
  for mode in missing empty unknown undefined null auto known; do
    reset_evidence
    if [[ "$event" == REQUEST_CHANGES ]]; then write_change_request; else write_payload "$event" "$CLEAN"; fi
    python3 - "$EV/payload.json" "$mode" <<'PYTEST'
import json, sys
path, mode = sys.argv[1:]
p = json.load(open(path))
lines = []
for line in p['body'].splitlines():
    if line.startswith('| Model |'):
        if mode == 'missing':
            continue
        value = '' if mode == 'empty' else 'reviewer: fixture-v1' if mode == 'known' else mode
        line = f'| Model | {value} |'
    lines.append(line)
p['body'] = '\n'.join(lines)
json.dump(p, open(path, 'w'))
PYTEST
    if [[ "$mode" == missing || "$mode" == known ]]; then
      [[ "$(gate)" == 0 ]] || fail "gate: $event must accept $mode attribution"
    else
      blocked_with 'template Model must contain only known identities' || fail "gate: $event must reject $mode attribution"
    fi
  done
  reset_evidence
  if [[ "$event" == REQUEST_CHANGES ]]; then write_change_request; else write_payload "$event" "$CLEAN"; fi
  python3 - "$EV/payload.json" <<'PYTEST'
import json, sys
p = json.load(open(sys.argv[1]))
p['body'] += '\n| Reasoning effort | high |'
json.dump(p, open(sys.argv[1], 'w'))
PYTEST
  blocked_with 'template row forbidden: Reasoning effort' || fail "gate: $event must reject public effort"
done

reset_evidence; write_payload COMMENT "$CLEAN"
blocked_with 'event COMMENT is not a verdict' || fail "gate: a COMMENT review is not a verdict"

reset_evidence; write_payload APPROVE "$CLEAN"
echo '{"kept":[],"body":[{"severity":"blocker","title":"caller breaks"}],"dropped":[]}' >"$EV/bound.json"
blocked_with 'blocker in ledger' || fail "gate: body blocker must block"

reset_evidence; write_payload APPROVE "pass=deep blockers=0 majors=0 reason=- open=- risk=high critic=failed"
blocked_with 'risk=high but critic=failed' || fail "gate: failed critic must block"

for scenario in 'APPROVE deep high ran' 'REQUEST_CHANGES deep high ran' \
    'APPROVE deep low skip' 'APPROVE light low skip' 'REQUEST_CHANGES light low skip'; do
  read -r event pass risk critic <<<"$scenario"
  scope="pass=$pass risk=$risk critic=$critic"
  reset_evidence
  unlink "$EV/behavior-checks.json"
  if [[ "$event" == REQUEST_CHANGES ]]; then
    write_change_request "$scope"
  else
    write_payload APPROVE "$scope blockers=0 majors=0 reason=- open=-"
  fi
  blocked_with 'behavior checks missing or unreadable' || fail "gate: $scenario accepted missing cases"
  python3 - "$EV/behavior-checks.json" "$HEAD" "$event" <<'PY'
import json, sys
from pathlib import Path
path, head, event = sys.argv[1:]
case = {
    "input": "Retry the write after cancelling the first attempt.",
    "expected": "One current attempt in the reader.",
    "observed": "The reader sees one current attempt.",
    "evidence": ["src/write.ts:15", "src/read.ts:23"],
    "outcome": "match",
}
if event == "REQUEST_CHANGES":
    case.update(outcome="finding", finding_title="Retry repeats the write",
                observed="Two attempts persist after a retry.")
checks = {
    "transitions": {"cases": [case]},
    "overlap": {"not_applicable": "The changed reader handles exactly one stored record."},
    "related_paths": {"not_applicable": "The changed operation has one public entry point."},
}
Path(path).write_text(json.dumps({"head": head, "checks": checks}))
PY
  [[ "$(gate)" == 0 ]] || fail "gate: $event rejected complete checks ($(cat "$TMP/gate.out"))"
  sed "s/$HEAD/old-head/g" "$EV/behavior-checks.json" >"$TMP/stale-checks.json"
  mv "$TMP/stale-checks.json" "$EV/behavior-checks.json"
  blocked_with 'behavior checks do not match the reviewed head' || fail "gate: $event accepted stale checks"
  sed "s/old-head/$HEAD/g; s/src\/write.ts:15/src\/write.ts/g" "$EV/behavior-checks.json" >"$TMP/no-line-checks.json"
  mv "$TMP/no-line-checks.json" "$EV/behavior-checks.json"
  blocked_with 'behavior check lacks a complete pinned case' || fail "gate: $event accepted unpinned evidence"
  if [[ "$event" == REQUEST_CHANGES ]]; then
    sed 's/src\/write.ts"/src\/write.ts:15"/g; s/Retry repeats the write/Missing second finding/g' \
      "$EV/behavior-checks.json" >"$TMP/incomplete-ledger.json"
    mv "$TMP/incomplete-ledger.json" "$EV/behavior-checks.json"
    blocked_with 'behavior check finding missing from bound ledger' || fail "gate: accepted a dropped case finding"
  fi
done

reset_evidence; write_payload APPROVE "$CLEAN"
printf '{"head":"%s","no_behavior_change":""}\n' "$HEAD" >"$EV/behavior-checks.json"
blocked_with 'no behavior change requires a reason' || fail "gate: accepted unexplained behavior exemption"
cat >"$EV/behavior-checks.json" <<EOF
{"head":"$HEAD","checks":{
  "transitions":{"not_applicable":"The changed calculation stores no state."},
  "overlap":{"not_applicable":"Inputs come from a single source."},
  "related_paths":{"not_applicable":"There is one entry point."}
}}
EOF
blocked_with 'record a behavior case' || fail "gate: accepted a behavior review with zero cases"
write_payload APPROVE 'pass=none blockers=0 majors=0 reason=- open=- risk=low critic=skip'
blocked_with 'review verdict requires a deep or light' || fail "gate: unreviewed diff passed approval"

reset_evidence; write_payload APPROVE "$CLEAN"
printf '{"head":"%s","risk":"high"}\n' "$HEAD" >"$EV/snapshot.json"
blocked_with 'deep review risk does not match the pinned snapshot' \
  || fail "gate: understated risk bypassed required behavior checks"

for pass in deep light none; do
  reset_evidence
  unlink "$EV/behavior-checks.json"
  reason=draft
  [[ "$pass" == none ]] || reason=review_pending
  write_payload DEFER "pass=$pass blockers=0 majors=0 reason=$reason open=- risk=low critic=skip"
  python3 - "$EV/payload.json" "$EV/defer.md" <<'PY'
import json, sys
from pathlib import Path
payload = json.loads(Path(sys.argv[1]).read_text())
Path(sys.argv[2]).write_text(payload["body"].replace("## Approved:", "## ⏸️ Deferred:"))
PY
  result="$(status "$TMP/gate.out" python3 "$GATE" --dir "$EV" --defer-body "$EV/defer.md" \
    --head "$HEAD" --me review-bot --ledger "$EV/bound.json")"
  if [[ "$pass" != none ]]; then
    [[ "$result" == 1 ]] || fail "gate: reviewed deferral accepted missing behavior checks"
    grep -q 'behavior checks missing or unreadable' "$TMP/gate.out" \
      || fail "gate: reviewed deferral accepted missing behavior checks"
  else
    [[ "$result" == 0 ]] || fail "gate: gate-only deferral requires no behavior checks"
  fi
done

reset_evidence; write_payload APPROVE "pass=light blockers=0 majors=0 reason=- open=- risk=low critic=skip"
cat >"$EV/reviews.json" <<'EOF'
[[{"id":7,"user":{"login":"review-bot"},"state":"CHANGES_REQUESTED","submitted_at":"2026-10-19T09:00:00Z",
   "body":"<!-- bulma-review: v=1 pass=deep sha=old blockers=1 majors=0 reason=- open=a:1:x preflight=1 -->"}]]
EOF
blocked_with 'needs pass=deep' || fail "gate: light flip after my change request must block"
write_payload APPROVE "$CLEAN"
[[ "$(gate)" == 0 ]] || fail "gate: deep flip after my change request must pass ($(cat "$TMP/gate.out"))"

reset_evidence; write_payload APPROVE "pass=light blockers=0 majors=0 reason=- open=- risk=low critic=skip"
cat >"$EV/comments.json" <<'EOF'
[[{"user":{"login":"review-bot"},"created_at":"2026-10-19T09:00:00Z",
   "body":"<!-- bulma-review: v=1 pass=light sha=old blockers=0 majors=0 reason=coverage open=- preflight=1 -->"}]]
EOF
blocked_with 'needs pass=deep' || fail "gate: light approve after coverage defer must block"

reset_evidence; write_payload APPROVE "pass=light blockers=0 majors=0 reason=- open=- risk=low critic=skip"
cat >"$EV/reviews.json" <<'EOF'
[[{"id":8,"user":{"login":"review-bot"},"state":"COMMENTED","submitted_at":"2026-10-19T09:00:00Z",
   "body":"<!-- bulma-review: v=1 pass=light sha=old blockers=0 majors=0 reason=coverage open=- preflight=1 -->"}]]
EOF
blocked_with 'needs pass=deep' || fail "gate: light approve after coverage comment must block"

reset_evidence; write_payload APPROVE "$CLEAN"
cat >"$EV/reviews.json" <<EOF
[[{"id":9,"user":{"login":"peer-bot","type":"User"},"state":"APPROVED","submitted_at":"2026-10-19T10:00:00Z","commit_id":"$HEAD"}]]
EOF
[[ "$(gate --bot-login peer-bot)" == 0 ]] || fail "gate: another bot's approval must not turn APPROVE into a COMMENT ($(cat "$TMP/gate.out"))"

reset_evidence; write_payload APPROVE "$CLEAN"
rm "$EV/actions.json"
{ [[ "$(gate)" == 5 ]] && grep -q 'CI_UNKNOWN' "$TMP/gate.out" && grep -q 'evidence missing' "$TMP/gate.out"; } \
  || fail "gate: missing evidence must defer ci_unknown ($(cat "$TMP/gate.out"))"
ok gate


# A non-green rollup only yields to a verified advisory plus real CI.
python3 -B - "$GATE" "$EV" "$HEAD" <<'PYTHON'
from copy import deepcopy
import json
from pathlib import Path
import runpy
import subprocess
import sys

script, folder, head = sys.argv[1:]
root = Path(folder)
gate = runpy.run_path(script)
identity = {"repo": "EmpathMSP/platform", "pr": 1058, "head": head, "base_ref": "main"}
qa = {"__typename": "StatusContext", "id": "qa", "context": "AI QA", "state": "PENDING",
      "isRequired": False}
label = {"__typename": "CheckRun", "id": "label", "name": "label", "status": "COMPLETED",
         "conclusion": "CANCELLED", "isRequired": False,
         "checkSuite": {"workflowRun": {"workflow": {"name": "Agent label"}}}}
jobs = [{"name": name, "status": "completed", "conclusion": "success"}
        for name in ("CI gate", "turbo build", "turbo check · test · build")]
run = {"workflowName": "CI", "name": "CI", "headSha": head, "status": "completed",
       "conclusion": "success", "event": "pull_request", "jobs": jobs}
actions = {"head": head, "runs": [run], "error": None}

def decision(contexts, state="PENDING", actions_data=actions, statuses=None, preflight=False, **overrides):
    evidence = {"snapshot": identity, "statuses": [statuses or []], "actions": actions_data,
                "rollup": {**identity, "state": state, "error": None,
                           "contexts": contexts, "totalCount": len(contexts), **overrides}}
    for name, value in evidence.items():
        (root / f"{name}.json").write_text(json.dumps(value))
    return gate["ci"](root, head, preflight=preflight)

assert decision([qa])["ci_overall"] == "success"
assert decision([{**qa, "isRequired": True}])["ci_overall"] == "pending"
assert decision([{**qa, "isRequired": None}])["ci_overall"] == "pending"
assert decision([{**qa, "state": "FAILURE"}], "FAILURE")["ci_overall"] == "failure"
assert decision([qa], totalCount=2)["ci_overall"] == "pending"
assert decision([qa], base_ref="staging")["ci_overall"] == "pending"
assert decision([qa], actions_data={**actions, "runs": []})["ci_overall"] == "pending"
assert decision([qa], actions_data={**actions, "runs": [{**run, "headSha": "b" * 40}]})["ci_overall"] == "unverified"
bad = deepcopy(actions)
bad["runs"][0]["jobs"][1]["conclusion"] = "failure"
assert decision([qa], actions_data=bad)["ci_overall"] == "failure"
assert decision([qa, {**label, "conclusion": "FAILURE"}])["ci_overall"] == "pending"
assert decision([qa], statuses=[{"context": "AI QA", "state": "failure"}])["ci_overall"] == "failure"
assert decision([label], "FAILURE")["ci_overall"] == "success"
assert decision([{**label, "isRequired": True}], "FAILURE")["ci_overall"] == "failure"
assert decision([{**label, "conclusion": "FAILURE"}], "FAILURE")["ci_overall"] == "failure"
assert decision([label, {**qa, "state": "FAILURE"}], "FAILURE")["ci_overall"] == "failure"
selector = {"name": "select affected tests", "status": "completed", "conclusion": "skipped"}
readiness = {**qa, "context": "AI QA readiness (#1058)"}
for event, expected in (("workflow_dispatch", "success"), ("push", "success"), ("pull_request", "pending")):
    hosted = {**run, "event": event, "jobs": [*jobs, selector]}
    assert decision([readiness], actions_data={**actions, "runs": [hosted]})["ci_overall"] == expected

decision([{**qa, "isRequired": True}])
result = subprocess.run([sys.executable, "-B", script, "--ci-only", "--dir", folder,
                         "--head", head, "--me", "tester"], check=False, capture_output=True)
assert result.returncode == 1 and json.loads(result.stdout)["ci_overall"] == "pending"

# Same check name, distinct workflows and apps. Only GitHub's flag on the
# concrete failing record authorizes deferral.
required_green = {**label, "id": "required", "name": "Package", "conclusion": "SUCCESS",
                  "isRequired": True, "checkSuite": {"app": {"slug": "build-provider"}}}
optional = {**label, "id": "optional", "name": "Package",
            "detailsUrl": "https://example.test/check/1",
            "checkSuite": {"app": {"slug": "github-actions"},
                           "workflowRun": {"workflow": {"name": "Build and publish"}}}}
for conclusion in ("CANCELLED", "FAILURE"):
    job = {**optional, "conclusion": conclusion}
    assert decision([job, required_green], "FAILURE", preflight=True)["ci_overall"] == "unverified"
    assert decision([job, required_green], "FAILURE")["ci_overall"] == "failure"
    result = subprocess.run([sys.executable, "-B", script, "--ci-only", "--dir", folder,
                             "--head", head, "--me", "tester"], check=False, capture_output=True)
    assert result.returncode == 5 and json.loads(result.stdout)["ci_overall"] == "unverified"

    required_red = {**job, "isRequired": True}
    result = decision([required_red], "FAILURE", preflight=True,
                      actions_data={**actions, "error": "403"})
    assert result["ci_overall"] == "failure"
    assert result["reasons"] == [
        f"required check {conclusion.lower()}: "
        "[Build and publish / Package (github-actions)](https://example.test/check/1)"
    ]
    assert decision([required_red], "FAILURE", preflight=True,
                    base_ref="staging")["ci_overall"] == "unverified"
    assert decision([required_red], "FAILURE", preflight=True,
                    totalCount=2)["ci_overall"] == "unverified"
    assert decision([required_red, required_red], "FAILURE", preflight=True)["ci_overall"] == "unverified"
    assert decision([{**job, "isRequired": None}], "FAILURE", preflight=True)["ci_overall"] == "unverified"
    assert decision([required_red], "FAILURE", preflight=True,
                    head="b" * 40, actions_data={**actions, "error": "403"})["ci_overall"] == "unverified"

    pending = {**required_green, "conclusion": None, "status": "IN_PROGRESS"}
    assert decision([job, pending], "FAILURE", preflight=True)["ci_overall"] == "pending"

red_status = {**qa, "context": "External verification", "state": "ERROR"}
assert decision([red_status], "ERROR", preflight=True)["ci_overall"] == "unverified"
assert decision([{**red_status, "isRequired": True}], "ERROR", preflight=True)["ci_overall"] == "failure"

# Platform #1142 kept both the cancelled and successful attempts visible.
# Match each optional outcome to its exact Actions job before certifying CI.
preview_run = "https://github.com/EmpathMSP/platform/actions/runs/52817338489"
preview_job = preview_run + "/job/163494007503"
preview_retry = "https://github.com/EmpathMSP/platform/actions/runs/52817499371"
preview_retry_job = preview_retry + "/job/163494701493"
preview = {**label, "id": "preview", "name": "Build preview UI", "detailsUrl": preview_job,
           "checkSuite": {"app": {"slug": "github-actions"},
                          "workflowRun": {"workflow": {"name": "Preview PR"}}}}
retry = {**preview, "id": "preview-retry", "conclusion": "SUCCESS", "detailsUrl": preview_retry_job}
retry_run = {**run, "name": "Preview PR", "workflowName": "Preview PR", "url": preview_retry,
             "jobs": [{"name": retry["name"], "url": preview_retry_job,
                       "status": "completed", "conclusion": "success"}]}
for conclusion in ("CANCELLED", "FAILURE"):
    failed = {**preview, "conclusion": conclusion}
    old_job = {"name": preview["name"], "url": preview_job, "status": "completed", "conclusion": conclusion.lower()}
    old_run = {**retry_run, "url": preview_run, "jobs": [old_job], "conclusion": conclusion.lower()}
    evidence = {**actions, "runs": [run, old_run, retry_run]}
    for preflight in (False, True):
        result = decision([failed, retry], "FAILURE", actions_data=evidence, preflight=preflight)
        assert result == {"ci_overall": "success", "rollup": "FAILURE", "reasons": []}, result
    result = subprocess.run([sys.executable, "-B", script, "--publication-ci", "--dir", folder,
                             "--head", head, "--me", "tester"], check=False, capture_output=True)
    assert result.returncode == 0 and json.loads(result.stdout)["ci_overall"] == "success"

    assert decision([{**failed, "isRequired": True}, retry], "FAILURE",
                    actions_data=evidence)["ci_overall"] == "failure"
    assert decision([failed, retry], "FAILURE", actions_data={**actions, "runs": [old_run]})["ci_overall"] == "unknown"
    assert decision([failed, retry], "FAILURE", actions_data={**actions, "runs": [run, retry_run]})["ci_overall"] == "unverified"
    wrong_url = {**old_run, "jobs": [{**old_job, "url": preview_run + "/job/42"}]}
    assert decision([failed, retry], "FAILURE",
                    actions_data={**actions, "runs": [run, wrong_url, retry_run]})["ci_overall"] == "unverified"
    assert decision([failed, {**qa, "state": "FAILURE"}, retry], "FAILURE",
                    actions_data=evidence)["ci_overall"] == "failure"
PYTHON
reset_evidence
ok gate-advisory-ci-with-required-execution

# --- skill contract ---

grep -q 'Do not Read product files until Phase 1' "$SKILL/nodes/fetch.md" \
  || fail "fetch.md must delay product-file Read until Phase 1"
grep -q 'classify-risk.py' "$SKILL/nodes/fetch.md" \
  || fail "fetch.md must run classify-risk.py"
grep -q 'Do not Read product files in this phase' "$SKILL/nodes/review.md" \
  || fail "review.md Phase 1 must run before product-file Read"
grep -q 'AC.md' "$SKILL/nodes/review.md" \
  || fail "review.md must write AC.md before Reads"
grep -q 'bind-findings.py' "$SKILL/nodes/review.md" \
  || fail "review.md Phase 10 must run bind-findings.py"
grep -q '4.3' "$SKILL/nodes/review.md" \
  || fail "review.md must call fetch §4.3 after the AC checklist"
grep -q 'spawn_worker' "$SKILL/nodes/critic.md" \
  || fail "critic.md must spawn_worker"
grep -q 'high-risk critic' "$SKILL/SKILL.md" \
  || fail "SKILL.md must name the high-risk critic exception"
if grep -q 'Single-PR stays on the main thread' "$SKILL/SKILL.md"; then
  fail "unqualified Single-PR main-thread rule blocks the critic"
fi
grep -q 'critic' "$SKILL/GRAPH.md" || fail "GRAPH.md must name critic"
grep -q 'publish' "$SKILL/GRAPH.md" || fail "GRAPH.md must name publish"
grep -q 'high-risk critic' "$REVIEWER/nodes/code_review.md" \
  || fail "reviewer code_review node must name the high-risk critic"
python3 - "$SKILL/nodes/review.md" <<'PY' || fail "Tests phase must run before Correctness"
import pathlib, sys
text = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
i_tests = text.find("### Phase 4 — Tests")
i_corr = text.find("### Phase 5 — Correctness")
if i_tests < 0 or i_corr < 0 or i_tests > i_corr:
    raise SystemExit(1)
PY
grep -q 'axis' "$SKILL/nodes/review.md" || fail "review.md must require axis on findings"
grep -q 'CONTRIBUTING.md' "$SKILL/nodes/review.md" \
  || fail "standards must read CONTRIBUTING.md when present"
grep -q 'Accessibility' "$SKILL/nodes/review.md" || fail "review.md must gate accessibility"
grep -q 'package.json' "$SKILL/nodes/review.md" || fail "review.md must gate dependencies"
grep -q 'Acceptance' "$SKILL/nodes/publish.md" || fail "publish.md must render Acceptance"
grep -q 'Contracts' "$SKILL/nodes/critic.md" || fail "critic.md must name the contracts lens"
grep -q 'Integration / state' "$SKILL/nodes/critic.md" \
  || fail "critic.md must name the integration lens"
grep -q 'Security / data loss' "$SKILL/nodes/critic.md" \
  || fail "critic.md must name the security lens"
grep -q 'Do not vote' "$SKILL/nodes/critic.md" || fail "critic.md must forbid voting findings off"
grep -q -- '--churn' "$SKILL/nodes/fetch.md" || fail "fetch.md must pass churn into classify-risk"
ok skill-contract

python3 - "$SKILL" <<'PY' || fail "approval preflight contract"
import pathlib, sys
root = pathlib.Path(sys.argv[1])
skill = (root / 'SKILL.md').read_text()
assert "Other reviewers' state is ignored" not in skill
preflight = (root / 'references/PREFLIGHT.md').read_text()
collector = (root / 'scripts/snapshot.py').read_text()
for required in ('reviewThreads', 'pageInfo', '--paginate', 'statusCheckRollup', '--log-failed'):
    assert required in collector, required
assert 'check-runs' not in collector and 'check-suites' not in collector
fetch = (root / 'nodes/fetch.md').read_text()
assert 'gh pr checks "$PR"' not in fetch and 'gh run view' in fetch
gates = (root / 'nodes/gates.md').read_text()
assert '| `isDraft` without manual `--draft` | DEFER, `reason=draft`, before fetching the diff |' in gates
assert '| `ci_overall` = failure | DEFER, `reason=ci_red`' in gates
assert 'ci_overall` = unverified' in gates and 'not a deferral' in gates
for required in ('in_reply_to_id', 'DISMISSED',
                 'CI did not run', 'not verified (tooling)', 'reviewed_sha == headRefOid',
                 'Critical/High', 'PR_FILES.txt', 'I did not inspect the diff',
                 'private job report', 'actions.json'):
    assert required in preflight, required
assert 'needs human sign-off' not in preflight
assert 'needs human approval' not in preflight
assert 'Human sign-off' not in (root / 'scripts/gate.py').read_text()
assert 'needs human' not in (root / 'scripts/gate.py').read_text()
for node in ('pass_decision', 'gates', 'verdict', 'publish'):
    assert 'PREFLIGHT.md' in (root / f'nodes/{node}.md').read_text(), node
publish = (root / 'nodes/publish.md').read_text()
assert publish.index('PREFLIGHT.md') < publish.index('python3 scripts/publish.py')
assert '## ✅ Approved:' not in publish.split('```markdown', 1)[1].split('```', 1)[0]
assert 'JSON receipt' in publish and 'commit_id' in publish
review = (root / 'nodes/review.md').read_text()
assert '{ success, data }' in review and 'cause_path' in review
assert 'Uncertainty about a major or a nit disappears' not in review
assert 'keeps its severity' in review
assert 'gate.py' in publish and 'scripts/publish.py' in publish
assert '--payload "$PAYLOAD"' in publish and '--defer-body "$BODY"' in publish
assert 'dismissals' in preflight and 'Retire my stale approval' in preflight
critic = (root / 'nodes/critic.md').read_text()
assert 'critic=failed' in critic and 'still publish' not in critic
verdict = (root / 'nodes/verdict.md').read_text()
assert 'anchored to a changed path' not in verdict and 'wherever it surfaces' in verdict
assert 'Loaded by another reviewer' in skill
PY
ok approval-preflight-contract

# --- ci-scope: do build/test workflows run on PRs into this base? ---
SCOPE="$SKILL/scripts/ci-scope.py"
WF="$TMP/wf"; mkdir -p "$WF"
cat >"$WF/build.yml" <<'EOF'
name: Build
on:
  push:
    branches: [main]
  pull_request:
    branches:
      - main
      - 'release/**'   # release lines
jobs:
  build:
    runs-on: ubuntu-latest
EOF
cat >"$WF/review-bot.yml" <<'EOF'
name: Review bot
on: [pull_request]
jobs:
  review:
    runs-on: ubuntu-latest
EOF
scope_of() { python3 -I "$SCOPE" --workflows "$WF" --base "$1" --default-branch main | python3 -c 'import json,sys; print(json.load(sys.stdin)["scope"])'; }
[[ "$(scope_of feature/dev-1)" == out_of_scope ]] || fail "ci-scope: feature base must be out of scope"
[[ "$(scope_of release/2026/10)" == in_scope ]] || fail "ci-scope: release/** must match"
[[ "$(scope_of main)" == in_scope ]] || fail "ci-scope: default branch is never out of scope"
cat >"$WF/build.yml" <<'EOF'
name: Build
on:
  pull_request:
    branches-ignore: ['feature/*']
jobs:
  test:
    runs-on: ubuntu-latest
EOF
[[ "$(scope_of feature/dev-1)" == out_of_scope ]] || fail "ci-scope: branches-ignore must exclude"
[[ "$(scope_of hotfix/a)" == in_scope ]] || fail "ci-scope: branches-ignore must keep others"
cat >"$WF/build.yml" <<'EOF'
name: Build
on:
  pull_request:
jobs:
  test:
    runs-on: ubuntu-latest
EOF
[[ "$(scope_of feature/dev-1)" == in_scope ]] || fail "ci-scope: unfiltered pull_request covers every base"
cat >"$WF/build.yml" <<'EOF'
name: Build
on: { pull_request: { branches: [main] } }
jobs:
  test:
    runs-on: ubuntu-latest
EOF
[[ "$(scope_of feature/dev-1)" == unknown ]] || fail "ci-scope: unreadable build workflow must be unknown"
rm "$WF/build.yml"
[[ "$(scope_of feature/dev-1)" == unknown ]] || fail "ci-scope: no build/test workflow at all must be unknown"
[[ ! -d "$SKILL/scripts/__pycache__" ]] || fail "ci-scope must not write __pycache__"
ok ci-scope

# --- convergence, rebase-only, project knowledge ---
python3 - "$SKILL" <<'PY'
import sys
from pathlib import Path
root = Path(sys.argv[1])
skill = (root / 'SKILL.md').read_text()
decide = (root / 'nodes/pass_decision.md').read_text()
review = (root / 'nodes/review.md').read_text()
publish = (root / 'nodes/publish.md').read_text()
verdict = (root / 'nodes/verdict.md').read_text()
fetch = (root / 'nodes/fetch.md').read_text()
assert 'Converge, do not loop' in skill and '## Convergence' in decide
assert 'round=<n>' in decide and 'round=1' in publish
assert '## Rebase only' in decide and 'git patch-id --stable' in decide
assert 'reason=rebase' in decide and 'Rebase only' in fetch
assert '"instances"' in review and 'Same in' in publish
assert 'REVIEW.md' in review and '## Gotchas' in review
assert 'Reuse (major)' in review and 'duplicates an existing one' in verdict
assert 'root changelog' in review and 'root changelog' in verdict
assert 'disputes the finding' in fetch
assert 'Review focus' in publish and 'Human focus' not in publish and 'Nothing to fix.' in publish
assert 'Not verified' in publish and 'Never hand the merge to a person' in (root / 'references/VOICE.md').read_text()
assert 'DEFER `reason=uncertainty`' not in verdict and 'DEFER `reason=coverage`' not in verdict
assert '**Three verdicts only: APPROVE, REQUEST_CHANGES, DEFER.**' in verdict
assert 'reason=acceptance_pending' not in verdict and 'Merge guidance' in verdict
assert '## 💬 Reviewed, no blockers' not in publish and 'bot_quorum' not in verdict
assert 'unlikely conditions' in review
PY
ok convergence-contract

# A draft/conflict artifact does not replace findings from the last code review.
reset_evidence
cat >"$EV/reviews.json" <<'JSON'
[[{"user":{"login":"review-bot"},"state":"DISMISSED","commit_id":"reviewed","html_url":"https://example.com/review",
   "submitted_at":"2026-10-19T09:00:00Z",
   "body":"<!-- bulma-review: v=1 pass=deep sha=reviewed blockers=1 majors=0 reason=- open=src/a.ts:2:repeat-write preflight=1 -->"},
   {"user":{"login":"other-bot"},"state":"APPROVED","commit_id":"other",
   "submitted_at":"2026-10-19T10:00:00Z","body":"<!-- bulma-review: v=1 pass=deep sha=other open=- -->"}]]
JSON
cat >"$EV/comments.json" <<'JSON'
[[{"user":{"login":"review-bot"},"created_at":"2026-10-19T11:00:00Z",
   "body":"## ⏸️ Deferred: repo#1\n\n<!-- bulma-review: v=1 pass=none sha=draft reason=draft open=- -->"}]]
JSON
python3 "$GATE" --context-only --dir "$EV" --head "$HEAD" --me review-bot >"$TMP/context.json"
assert_json "$TMP/context.json" "d['status'] == 'clear' and d['prior_code_review'] == {
  'sha': 'reviewed', 'pass': 'deep', 'open': 'src/a.ts:2:repeat-write', 'url': 'https://example.com/review'}"
write_payload APPROVE "pass=light blockers=0 majors=0 reason=- open=- risk=low critic=skip"
blocked_with 'needs pass=deep' || fail "gate: dismissal must not substitute for re-reviewing my earlier findings"
write_payload APPROVE "$CLEAN"
[[ "$(gate)" == 0 ]] || fail "gate: a clean deep follow-up can approve after dismissal"
ok gate-preserves-prior-code-review

# rebase-only detection: same change on a new base gives the same patch id
G="$TMP/rebase"
gc() { git -C "$G" -c user.name=t -c user.email=t@t "$@"; }
git init -q -b main "$G"
gc commit -q --allow-empty -m base
echo a >"$G/a.txt"; gc add a.txt; gc commit -q -m a
gc checkout -q -b pr
echo feature >"$G/f.txt"; gc add f.txt; gc commit -q -m feature
PRIOR="$(gc rev-parse HEAD)"
gc checkout -q main
echo b >"$G/b.txt"; gc add b.txt; gc commit -q -m b
gc checkout -q pr
gc rebase -q main
NEW_HEAD="$(gc rev-parse HEAD)"
pid() { gc diff "$(gc merge-base main "$1")" "$1" | git -C "$G" patch-id --stable | cut -d' ' -f1; }
[[ "$PRIOR" != "$NEW_HEAD" ]] || fail "rebase did not move head"
[[ "$(pid "$PRIOR")" == "$(pid "$NEW_HEAD")" ]] || fail "rebase-only: patch ids differ"
echo more >>"$G/f.txt"; gc commit -q -am more
[[ "$(pid "$PRIOR")" != "$(pid HEAD)" ]] || fail "rebase-only: content change not detected"
ok rebase-only-patch-id

if grep -rniIE --exclude-dir=__pycache__ 'empath|chargebee|frontegg|zitadel|dynamo' "$ROOT/skills" "$ROOT/agents" "$ROOT/commands"; then
  fail "product or vendor names leaked into skills"
fi
ok no-project-knowledge

echo "all passed"

PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT/tests/lib/test_review_snapshot.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT/tests/lib/test_review_publish.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT/tests/lib/test_review_batches.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT/tests/lib/test_verified_review_scope.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT/tests/lib/test_contract_leads.py"
