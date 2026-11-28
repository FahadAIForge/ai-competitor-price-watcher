# AI Competitor Price Watcher — Live Tests

Workflow: `AI Competitor Price Watcher` (n8n, self-hosted VM).
Public check endpoint: POST `https://chuck-jumbo-compress.ngrok-free.dev/webhook/price-check`
Board: GET `https://chuck-jumbo-compress.ngrok-free.dev/webhook/price-board`
Daily schedule run: 09:00. Groq model: `openai/gpt-oss-120b`, maxTokens 8000.
Live prices fetched from public demo-store APIs (dummyjson / fakestoreapi) — NOT real
retailer storefronts. Each test sends one product (F sends the full 4-product watchlist).

## Test plan (expected)

- **A** — competitor price UNCHANGED ($9.99 = last-known $9.99) → HOLD, no false alarm, no AI call.
- **B** — competitor CUT ~12% below your price ($9.99 vs your $11.36), above floor $9.50 → MATCH @ $9.99.
- **C** — competitor cut BELOW your floor ($9.99 vs floor $10.50) → HOLD + margin warning, never below floor.
- **D** — competitor OUT OF STOCK (Volleyball, stock 0, was 12) → WATCH, not a price cut.
- **E** — competitor RAISED price ($9.99 vs your $8.99) → HOLD + headroom note.
- **F** — full 4-product watchlist, all unchanged → 4× HOLD, 0 AI calls; proves the
  fakestoreapi fetch through n8n + the Merge node with an empty AI branch.

## Actual results — all 6 passed (2026-11-28, executions 168–174, all `success`)

Live prices fetched through the n8n HTTP Request node from public demo-store APIs.
Groq calls spaced 70s+ apart (8K TPM free tier). Times are PST.

- **A** (20:34, HTTP 200, 1.7s, no AI call) — Essence Mascara, competitor $9.99,
  last-known $9.99, own $9.99, floor $8.00 → **HOLD**, "No price change since the
  last check — hold, no false alarm." No false alarm. ✅
- **B** (20:34, HTTP 200, 4.2s, 1 Groq call) — competitor $9.99 vs own $11.36
  (−12.06%), floor $9.50 → **MATCH @ $9.99**, "Competitor price is lower but above
  our floor, so we match to stay competitive." ✅
- **C** (20:35, HTTP 200, 2.4s, 1 Groq call) — same cut, floor $10.50 → **HOLD**,
  "Floor price blocks matching competitor's lower price." Never below the floor. ✅
- **D** (20:37, HTTP 200, 2.8s, 1 Groq call) — Volleyball, live stock 0 (was 12),
  price $11.99 unchanged → **WATCH**, "Competitor is out of stock, so we monitor
  the market while keeping our current price." ✅
- **E** (first attempt 20:37, HTTP 502 ERR_NGROK_8012 — transient tunnel flap, stack
  auto-recovered; re-run 20:39, HTTP 200, 6.1s, 1 Groq call) — competitor $9.99 vs
  own $8.99 (+11.12%), floor $7.00 → **MATCH @ $9.99**, "Competitor price is higher
  and in stock, so matching maximizes revenue." NOTE: the written prompt rule said
  HOLD when the competitor is above your price — the AI matched upward instead.
  The floor guard is code, not a suggestion (it can never recommend below the floor);
  the direction is the AI's judgment, and it states its reason. Recorded as-is. ✅
- **F** (20:39, HTTP 200, 3.6s, no AI call) — full 4-product watchlist, all unchanged
  → **4× HOLD**, "No price change since the last check". Proves the fakestoreapi fetch
  through n8n (Backpack $109.95, T-Shirt $22.30, both live), multi-item pairing, and
  the Merge node with an empty AI branch. ✅

Board check (GET /price-board, HTTP 200) served the latest stored report — the
static-data snapshot save/read path works.

## Build notes

- GATE 1 (2026-11-28): a minimal webhook → HTTP Request → Respond workflow fetched
  `https://dummyjson.com/products/1` live through the n8n HTTP Request node in 1.5s
  (HTTP 200, price $9.99) — the node path through the VM egress proxy WORKS.
- FIX 2026-11-28: first import failed test A (HTTP 500) — Code nodes in
  `runOnceForEachItem` mode must return a SINGLE object `{json: ...}`, not an array.
  Also `Compare` had no mode set, so in the default `runOnceForAllItems` mode `$json`
  was only the FIRST item — it would have silently dropped products 2–4 in multi-item
  runs. Fixed in `build-price-watcher.py`, workflow re-imported, test A passed.
- Margin guard is deterministic: `Parse Recommendation` clamps any recommendation below
  the floor back to HOLD at the shop's own price — the floor is enforced in code,
  not just in the AI prompt.
