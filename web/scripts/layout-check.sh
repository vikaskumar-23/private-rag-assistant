#!/usr/bin/env bash
# Browser check: in a short window with a long chat, the page itself must never scroll; only
# the chat, the source page and the panels scroll inside it. Needs agent-browser and a running
# showcase build (npm run build:showcase && npx vite preview --port 5181).
set -e
URL=${1:-http://localhost:5181}
B="agent-browser --session layout-check"
check() {
  $B set viewport "$1" "$2" > /dev/null
  $B open "$URL/" > /dev/null
  sleep 2
  if [ "$1" -lt 768 ]; then $B find role button --name "Documents and chats" click > /dev/null; fi
  $B find role button --name "Process documents" click > /dev/null
  sleep 8
  if [ "$1" -lt 768 ]; then $B find role button --name "Close documents" click > /dev/null; fi
  for q in "What is the minimum password length for single-factor authentication?" \
           "Can verifiers make people change their passwords every 90 days?" \
           "For 2026, what is the monthly exclusion for qualified parking?" \
           "How many weeks of paid parental leave must employers offer?"; do
    $B find role button --name "$q" click > /dev/null
    sleep 4
  done
  local plain open
  plain=$($B eval 'document.documentElement.scrollHeight - innerHeight')
  $B find role button --name "1 irs-pub-15b.pdf, page 2" click > /dev/null || true
  sleep 2
  open=$($B eval 'document.documentElement.scrollHeight - innerHeight')
  echo "$1x$2: extra page height $plain px, with source page open $open px"
  [ "$plain" = "0" ] && [ "$open" = "0" ]
}
trap '$B close > /dev/null 2>&1' EXIT
check 1440 600
check 390 600
echo "layout check passed"
