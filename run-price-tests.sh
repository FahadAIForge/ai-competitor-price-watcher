#!/bin/bash
# Run the Price Watcher live tests with 70s spacing (Groq free tier: 8K TPM).
# B/C/D/E each make 1 Groq call; A/F make none (unchanged -> HOLD branch, no AI).
cd /home/hatch/workspace/linkedin/staged/2026-11-28-price-watcher
for t in b c d e f; do
  echo "=== test $t $(date +%H:%M:%S) ==="
  curl -s -X POST https://chuck-jumbo-compress.ngrok-free.dev/webhook/price-check \
    -H 'Content-Type: application/json' --data @tests/test-$t.json \
    -o tests/test-$t.html -w "HTTP %{http_code} in %{time_total}s\n" --max-time 180
  if [ "$t" != "f" ]; then sleep 70; fi
done
echo "=== done $(date +%H:%M:%S) ==="
WID=$(sqlite3 /home/hatch/.n8n/database.sqlite "SELECT id FROM workflow_entity WHERE name='AI Competitor Price Watcher' ORDER BY updatedAt DESC LIMIT 1;")
echo "workflow: $WID"
sqlite3 /home/hatch/.n8n/database.sqlite "SELECT id, status, startedAt FROM execution_entity WHERE workflowId='$WID' ORDER BY startedAt DESC LIMIT 8;"
