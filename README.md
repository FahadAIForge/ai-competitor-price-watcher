# AI Competitor Price Watcher

An n8n workflow that watches a competitor's prices every day and tells a small
shop what to do about it — MATCH, HOLD, CUT or WATCH — with a price floor the
recommendation can never go below.

## The problem

Online prices move fast. On Amazon best-sellers tracked for six weeks, only 13%
kept the same Buy Box price — half changed price more than 14 times (Cavallo /
Billion Prices Project, via Shifter). A weekly price check misses weekend sales
and one-day flash sales (OwlHound). If you check once a week, you are pricing
last week's market.

## How it works

A shop gives it a product URL, its own price and a price floor. The workflow:

1. **Load Products** — a static watchlist, or products posted to the check webhook.
2. **Fetch Competitor Page** — an HTTP Request fetches each live competitor page.
3. **Extract Price** — price, stock and availability are parsed from the live JSON.
4. **Compare** — change % vs the last-known price, gap to your price, floor check —
   all computed deterministically in code.
5. **IF Price Changed?** — unchanged products go straight to HOLD (no AI call, no
   false alarm). Changed products go to the AI.
6. **Recommend Action (AI Agent + Groq `openai/gpt-oss-120b`)** — recommends MATCH /
   HOLD / CUT / WATCH as JSON.
7. **Parse Recommendation** — parses the AI's JSON and enforces the margin guard **in
   code**: any recommendation below the floor is clamped back to HOLD at the shop's
   own price. Out-of-stock always becomes WATCH.
8. **Build Report** — a dated HTML price-action report; the latest report is saved
   and served on the price board.

## Triggers & endpoints

- **Schedule Trigger** — daily run at 09:00.
- **POST `/webhook/price-check`** — run a check on demand:
  `{"products": [{"name", "url", "ownPrice", "floor", "lastKnownPrice", "lastKnownStock"}]}`
  (omit `products` to check the static watchlist). Returns the HTML report.
- **GET `/webhook/price-board`** — serves the latest stored report (no AI call on read).

## Live tests (2026-11-28, 6/6 passed)

Prices fetched live from public demo-store APIs (dummyjson / fakestoreapi) — not
real retailer storefronts; the mechanism is the showcase.

| Test | Situation | Result |
|------|-----------|--------|
| A | Price unchanged ($9.99) | HOLD — no false alarm, no AI call |
| B | Competitor cut 12% below your price ($11.36 → $9.99), above floor $9.50 | MATCH @ $9.99 |
| C | Same cut, floor $10.50 | HOLD — floor blocks the match |
| D | Competitor out of stock (Volleyball, stock 0) | WATCH |
| E | Competitor raised above your price ($8.99 → $9.99) | MATCH @ $9.99 — take the extra margin |
| F | Full 4-product watchlist, all unchanged | 4× HOLD, no AI calls |

One honest note: in test E the written prompt rule said HOLD when the competitor is
above your price — the AI matched upward instead, arguing the extra margin was worth
taking. The floor is enforced by code, so a recommendation can never go below it;
the direction is the AI's judgment, and it states its reason in the report.
Full results in `price-watcher-TESTS.md`.

## Files

- `price-watcher.json` — the workflow (import with `n8n import:workflow`)
- `build-price-watcher.py` — generates the workflow JSON
- `price-watcher-TESTS.md` — live test results
- `run-price-tests.sh` — runs the 6 live tests (70s Groq spacing)
- `tests/` — test payloads (`.json`) and returned reports (`.html`)
- `price-watcher-wide-1080.jpg` — full-canvas editor screenshot

## Limits

- Demo watchlist uses public demo-store APIs. Point it at a real competitor page and
  the same check runs — but JS-rendered retailer pages may need a JSON endpoint
  (e.g. Shopify `.json`) to extract the price reliably.
- No email/Sheets step: the VM egress proxy blocks Gmail/Sheets API calls.
- Built 2026-11-28 as a daily LinkedIn showcase project (CTA: DM "PRICE").
