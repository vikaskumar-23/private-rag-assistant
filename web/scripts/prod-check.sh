#!/usr/bin/env bash
# Real-browser check of the hosted site. Signed out: the three samples are listed, sign-in is
# offered, nothing on the page or in the bundle points at a local server, and Experiments has its
# reports. Signed in (with a throwaway account it creates and deletes): upload a PDF, process it,
# ask, open a citation, sign out; the page must also fit at 390, 360 and 320 px.
# PRAG_CHECK_SIGNED_OUT_ONLY=1 stops before signing in. Saves desktop and phone screenshots. Needs
# agent-browser and curl.
# Each network may create 10 accounts a day; past that, create a throwaway account elsewhere and
# pass it as PRAG_CHECK_EMAIL and PRAG_CHECK_PASSWORD (it is still deleted at the end).
# Usage: bash web/scripts/prod-check.sh [url] [screenshot folder]
set -euo pipefail
URL=${1:-https://privaterag-app.vercel.app}
OUT=${2:-prod-check-out}
PDF="$(cd "$(dirname "$0")/../.." && pwd)/api/evals/corpus/postgresql-17-backup-and-restore.pdf"  # 17 pages; accounts get no samples
B="agent-browser --session prod-check"
EMAIL=${PRAG_CHECK_EMAIL:-"check-$(date +%s)-$RANDOM@example.com"}
PASSWORD=${PRAG_CHECK_PASSWORD:-"check-$RANDOM-$RANDOM-pass"}
mkdir -p "$OUT"
fail() { echo "FAIL: $*"; $B screenshot "$OUT/failed.png" > /dev/null 2>&1 || true; exit 1; }
ok() { echo "ok   $*"; }
js() { $B eval "$1" | tr -d '"'; }
# Polls a JS expression until it is true; gives up after $2 seconds.
until_true() {
  local i
  for ((i = 0; i < $2; i += 3)); do [ "$(js "$1")" = "true" ] && return 0; sleep 3; done
  return 1
}
# Signed in on a phone: nothing may be wider than the screen, and each header button must be inside it.
signed_in_fits() {
  local px wide
  for px in 390 360 320; do
    $B set viewport "$px" 900 > /dev/null
    sleep 1
    wide=$(js "document.documentElement.scrollWidth > $px || [...document.querySelectorAll('header button, header a')].some(e => e.getBoundingClientRect().right > $px)")
    [ "$wide" = "false" ] || fail "$px px signed in: the page is wider than the screen"
    [ "$(js "!!document.querySelector('header button[title=\"Sign out\"]')")" = "true" ] || fail "$px px signed in: no Sign out button"
    $B screenshot "$OUT/signed-in-$1-$px.png" > /dev/null
  done
  ok "signed in, $1: the page fits at 390, 360 and 320 px"
}
cleanup() {
  $B close > /dev/null 2>&1 || true
  # Delete the throwaway account even when a step failed.
  local token
  token=$(curl -s -X POST "$URL/api/auth/login" -H 'Content-Type: application/json' -H 'X-PrivateRAG: 1' \
    -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\"}" | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')
  if [ -n "$token" ]; then
    curl -s -o /dev/null -w "cleanup: account delete %{http_code}\n" -X DELETE "$URL/api/auth/account" \
      -H "Authorization: Bearer $token" -H 'Content-Type: application/json' -H 'X-PrivateRAG: 1' -d "{\"password\":\"$PASSWORD\"}"
  fi
}
trap cleanup EXIT

# 1. The bundle must be the hosted build.
bundle=$(curl -s "$URL/" | grep -oE '/assets/index-[A-Za-z0-9_-]+\.js' | head -1)
[ -n "$bundle" ] || fail "no bundle in $URL/"
code=$(curl -s "$URL$bundle")
grep -q 'localhost:8101' <<< "$code" && fail "bundle $bundle contains localhost:8101"
grep -q 'Sign in' <<< "$code" || fail "bundle $bundle has no sign-in"
ok "bundle $bundle is the hosted build"

# 2. Signed out, desktop and phone.
signed_out() {
  $B set viewport "$1" 900 > /dev/null
  $B open "$URL/" > /dev/null
  until_true "document.body.innerText.includes('Sign in')" 30 || fail "$1 px: no Sign in button"
  if [ "$1" -lt 768 ]; then $B find role button --name "Documents and chats" click > /dev/null; fi
  until_true "['nist-sp-800-63b-4.pdf','irs-pub-15b.pdf'].every(f => document.body.innerText.includes(f))" 60 \
    || fail "$1 px: sample documents not listed"
  local samples text
  samples=$(js "document.querySelectorAll('section[aria-labelledby=docs-heading] ul > li').length")
  [ "$samples" = "3" ] || fail "$1 px: expected 3 sample documents, found $samples"
  text=$(js "document.documentElement.outerHTML.includes('localhost') || document.body.innerText.includes('on this computer')")
  [ "$text" = "false" ] || fail "$1 px: local wording or localhost on the page"
  text=$(js "document.body.innerText.includes('Recorded') || document.documentElement.scrollWidth > $1 || document.documentElement.scrollHeight > 900")
  [ "$text" = "false" ] || fail "$1 px: showcase wording, or a page larger than the screen"
  $B screenshot "$OUT/signed-out-$1.png" > /dev/null
  ok "$1 px signed out: 3 samples, Sign in offered, no local or showcase wording, the page fits"
}
signed_out 1440
signed_out 390
signed_out 320
$B open "$URL/experiments" > /dev/null
until_true "document.body.innerText.includes('Found the right page')" 30 \
  || fail "Experiments shows no results: $(js "document.querySelector('main')?.innerText ?? ''")"
ok "Experiments shows its reports"

# 3. A first visitor on a sleeping GPU: signed out, a typed question, it must end in a cited
# answer. Waits (up to 6 min) for the worker to fall asleep first; the status route never wakes it.
for ((i = 0; i < 360; i += 10)); do
  state=$(curl -s "$URL/api/worker/status" -H "X-Visitor: 00000000-0000-4000-8000-000000000001" \
    | sed -n 's/.*"state":"\([a-z]*\)".*/\1/p')
  [ "$state" = "asleep" ] && break
  sleep 10
done
[ "$state" = "asleep" ] || fail "the GPU worker never fell asleep (state: $state)"
$B set viewport 1440 900 > /dev/null
$B open "$URL/" > /dev/null
until_true "document.body.innerText.includes('Sign in')" 30 || fail "no Sign in button"
until_true "document.querySelector('main textarea')?.disabled === false" 60 || fail "the question box stayed off"
cold=$(date +%s)
$B find label "Ask about your documents" fill "What is the minimum password length for single-factor authentication?" > /dev/null
$B press Enter > /dev/null
until_true "[...document.querySelectorAll('[data-answer=live][data-state=done] button')].some(b => b.innerText.includes('(source:'))" 480 \
  || fail "a cold first question got no cited answer"
$B screenshot "$OUT/signed-out-cold-answer-1440.png" > /dev/null
ok "signed out, from a sleeping GPU: live cited answer $(($(date +%s) - cold)) s after asking"

if [ -n "${PRAG_CHECK_SIGNED_OUT_ONLY:-}" ]; then  # e.g. when today's sign-up limit is used up
  echo "prod check passed (signed-out parts only); screenshots in $OUT"
  exit 0
fi

# 4. Signed in on desktop: create the account, upload, process, ask, open a citation.
$B set viewport 1440 900 > /dev/null
$B open "$URL/" > /dev/null
until_true "document.body.innerText.includes('Sign in')" 30 || fail "no Sign in button"
$B find role button --name "Sign in" click > /dev/null
[ -z "${PRAG_CHECK_EMAIL:-}" ] && $B find text "New here? Create an account" click > /dev/null
$B find label "Email" fill "$EMAIL" > /dev/null
$B find label "Password" fill "$PASSWORD" > /dev/null
if [ -z "${PRAG_CHECK_EMAIL:-}" ]; then submit="Create the account"; else submit="Sign in to your account"; fi
$B find role button --name "$submit" click > /dev/null
until_true "document.body.innerText.includes('Sign out')" 30 \
  || fail "not signed in: $(js "document.querySelector('dialog [role=alert]')?.innerText ?? ''")"
ok "signed in ($submit)"
signed_in_fits start
$B set viewport 1440 900 > /dev/null

$B upload 'section[aria-labelledby=docs-heading] input[type=file]' "$PDF" > /dev/null
until_true "document.body.innerText.includes('postgresql-17-backup-and-restore.pdf')" 60 || fail "upload not listed"
$B find role button --name "Process documents" click > /dev/null
# The first job of the day waits for a free GPU; the measured wait was about 4 minutes.
until_true "[...document.querySelectorAll('section[aria-labelledby=docs-heading] ul > li')].some(li => li.innerText.includes('postgresql-17') && li.innerText.includes('Ready ·'))" 420 \
  || fail "processing did not finish"
ok "uploaded and processed"

$B find label "Ask about your documents" fill "Which tool makes a backup of a single PostgreSQL database?" > /dev/null
$B press Enter > /dev/null
until_true "[...document.querySelectorAll('[data-answer=live][data-state=done] button')].some(b => b.innerText.includes('(source:'))" 300 \
  || fail "no cited answer"
ok "answer with a citation"
$B screenshot "$OUT/signed-in-answer-1440.png" > /dev/null
js "[...document.querySelectorAll('[data-answer=live][data-state=done] button')].find(b => b.innerText.includes('(source:')).click(), true" > /dev/null
until_true "!!document.querySelector('[aria-labelledby=source-heading]') && !document.querySelector('[aria-labelledby=source-heading]').innerText.includes('Opening page')" 30 \
  || fail "citation did not open the source page"
$B screenshot "$OUT/signed-in-source-1440.png" > /dev/null
ok "citation opens the source page"
$B press Escape > /dev/null
$B eval "window.confirm = () => true" > /dev/null  # the page asks before deleting
$B find role button --name "Remove postgresql-17-backup-and-restore.pdf" click > /dev/null
until_true "!document.querySelector('section[aria-labelledby=docs-heading]').innerText.includes('postgresql-17')" 30 \
  || fail "the document was not deleted"
ok "document deleted"

signed_in_fits answer

$B set viewport 1440 900 > /dev/null
$B find role button --name "Sign out" click > /dev/null
until_true "document.body.innerText.includes('Sign in') && !document.body.innerText.includes('Sign out')" 30 \
  || fail "sign-out did not return to the samples"
ok "signed out"
echo "prod check passed; screenshots in $OUT"
