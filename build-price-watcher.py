#!/usr/bin/env python3
"""Build the AI Competitor Price Watcher workflow JSON (n8n 2.47.7).

Design (3 triggers, first scheduled trigger + first live-fetch input of all showcases):
  Schedule Trigger (daily 09:00) ──┐
  Webhook POST /price-check ───────┤→ Load Products (static watchlist OR posted products)
  Webhook GET  /price-board ───────→ Read Snapshot → Respond — Price Board
  Load Products → Fetch Competitor Page (HTTP Request, live JSON) → Extract Price
  → Compare (vs last-known + floor) → IF Price Changed?
      true  → Recommend Action (AI Agent + Groq) → Parse Recommendation ──┐
      false → HOLD — No Change (Code) ────────────────────────────────────┤
  → Merge (append) → Build Report (HTML + saves staticData latestReport)
  → Route Report (IF trigger == 'webhook') → Respond — Price Report (webhook runs only;
    schedule runs end after Build Report — Respond errors without a webhook call).

NO Gmail/Sheets nodes (VM egress proxy blocks them). Margin guard is deterministic:
Parse Recommendation clamps any recommendation below the floor back to HOLD at own price.
Demo watchlist uses public demo-store APIs (dummyjson / fakestoreapi) — NOT real retailers.
"""
import json
import uuid

OUT = "/home/hatch/workspace/linkedin/staged/2026-11-28-price-watcher/price-watcher.json"


def nid():
    return str(uuid.uuid4())


# ---------------------------------------------------------------- nodes
def sticky():
    return {
        "id": nid(), "name": "README Note", "type": "n8n-nodes-base.stickyNote",
        "typeVersion": 1, "position": [0, 0],
        "parameters": {
            "color": 4,
            "content": "## AI Competitor Price Watcher (demo shop, 4 products)\nA shop gives a product URL + its own price + a price floor. The workflow fetches the LIVE competitor page, extracts the current price/stock, compares it with the last-known price and the floor, and AI recommends MATCH / HOLD / CUT with a margin guard — never below the floor. Output: a dated price-action report (HTML). Daily 09:00 schedule run; POST /price-check runs a check on demand; GET /price-board serves the latest stored report. Demo watchlist = public demo-store APIs (dummyjson / fakestoreapi), NOT real retailer storefronts. No email/sheet step (no Google APIs on this VM). Nobody is messaged.",
            "height": 300, "width": 460,
        },
    }


def schedule_trigger():
    return {
        "id": nid(), "name": "Schedule Trigger", "type": "n8n-nodes-base.scheduleTrigger",
        "typeVersion": 1.2, "position": [0, 320],
        "parameters": {
            "rule": {"interval": [{"field": "days", "daysInterval": 1,
                                    "triggerAtHour": 9, "triggerAtMinute": 0}]}
        },
    }


LOAD_PRODUCTS_JS = """const STATIC = [
  {name: 'Essence Mascara Lash Princess', url: 'https://dummyjson.com/products/1', ownPrice: 9.99, floor: 8.00, lastKnownPrice: 9.99, lastKnownStock: 99},
  {name: 'Red Nail Polish', url: 'https://dummyjson.com/products/5', ownPrice: 8.99, floor: 7.00, lastKnownPrice: 8.99, lastKnownStock: 79},
  {name: 'Fjallraven Backpack', url: 'https://fakestoreapi.com/products/1', ownPrice: 109.95, floor: 89.00, lastKnownPrice: 109.95, lastKnownStock: null},
  {name: 'Mens Casual T-Shirt', url: 'https://fakestoreapi.com/products/2', ownPrice: 22.30, floor: 18.00, lastKnownPrice: 22.30, lastKnownStock: null}
];
const body = $json.body || {};
const list = (body.products && body.products.length) ? body.products : STATIC;
const trigger = (body.products && body.products.length) ? 'webhook' : 'schedule';
const today = new Date().toISOString().slice(0, 10);
return list.map(p => ({json: {
  name: p.name || p.url, url: p.url,
  ownPrice: Number(p.ownPrice), floor: Number(p.floor),
  lastKnownPrice: Number(p.lastKnownPrice),
  lastKnownStock: (p.lastKnownStock === null || p.lastKnownStock === undefined) ? null : Number(p.lastKnownStock),
  trigger, today
}}));"""


def load_products():
    return {
        "id": nid(), "name": "Load Products", "type": "n8n-nodes-base.code",
        "typeVersion": 2, "position": [260, 320],
        "parameters": {"jsCode": LOAD_PRODUCTS_JS},
    }


def webhook_check():
    return {
        "id": nid(), "name": "Check Prices", "type": "n8n-nodes-base.webhook",
        "typeVersion": 2, "position": [0, 480],
        "notes": "POST a check here (JSON): {products: [{name, url, ownPrice, floor, lastKnownPrice, lastKnownStock}]}. Omit products for the static watchlist.",
        "parameters": {"httpMethod": "POST", "options": {},
                       "path": "price-check", "responseMode": "responseNode"},
        "webhookId": nid(),
    }


def webhook_board():
    return {
        "id": nid(), "name": "Price Board", "type": "n8n-nodes-base.webhook",
        "typeVersion": 2, "position": [0, 640],
        "notes": "GET the latest stored price-action report (no AI call on read).",
        "parameters": {"httpMethod": "GET", "options": {},
                       "path": "price-board", "responseMode": "responseNode"},
        "webhookId": nid(),
    }


READ_SNAPSHOT_JS = """const s = $getWorkflowStaticData('global');
const report = s.latestReport || null;
if (!report) {
  return [{json: {html: '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Competitor Price Watch</title></head><body style="font-family:Arial,sans-serif;margin:32px"><h1>AI Competitor Price Watcher</h1><p>No price report yet &mdash; the daily check has not run. Run a check first (POST /price-check) or wait for the 09:00 daily run.</p></body></html>', hasReport: false}}];
}
return [{json: {html: report.html, hasReport: true}}];"""


def read_snapshot():
    return {
        "id": nid(), "name": "Read Snapshot", "type": "n8n-nodes-base.code",
        "typeVersion": 2, "position": [260, 640],
        "parameters": {"jsCode": READ_SNAPSHOT_JS},
    }


def respond_board():
    return {
        "id": nid(), "name": "Respond — Price Board",
        "type": "n8n-nodes-base.respondToWebhook",
        "typeVersion": 1.1, "position": [520, 640],
        "parameters": {
            "respondWith": "text", "responseBody": "={{ $json.html }}",
            "options": {"responseHeaders": {"entries": [
                {"name": "Content-Type", "value": "text/html; charset=utf-8"}]}},
        },
    }


def http_fetch():
    return {
        "id": nid(), "name": "Fetch Competitor Page",
        "type": "n8n-nodes-base.httpRequest",
        "typeVersion": 4.2, "position": [520, 320],
        "parameters": {"method": "GET", "url": "={{ $json.url }}",
                       "options": {"timeout": 15000}},
    }


EXTRACT_JS = """// Pair each fetched page with its watchlist product by INDEX:
// the HTTP Request node returns items in input order (Promise.all order).
const products = $('Load Products').all().map(x => x.json);
const fetched = $input.all().map(x => x.json);
if (products.length !== fetched.length) throw new Error('Fetch/product count mismatch: ' + fetched.length + ' fetched for ' + products.length + ' products');
return fetched.map((f, i) => {
  const p = products[i];
  const price = (typeof f.price === 'number') ? f.price : Number(f.price);
  if (!isFinite(price)) throw new Error('No numeric price in fetch response for ' + p.url);
  const stock = (f.stock === undefined || f.stock === null) ? null : Number(f.stock);
  const availability = f.availabilityStatus || (stock === null ? 'Unknown' : (stock > 0 ? 'In Stock' : 'Out of Stock'));
  const name = f.title || p.name;
  return {json: {
    name, url: p.url,
    ownPrice: p.ownPrice, floor: p.floor,
    lastKnownPrice: p.lastKnownPrice, lastKnownStock: p.lastKnownStock,
    trigger: p.trigger, today: p.today,
    competitorPrice: price, competitorStock: stock, availability
  }};
});"""


def extract_price():
    return {
        "id": nid(), "name": "Extract Price", "type": "n8n-nodes-base.code",
        "typeVersion": 2, "position": [780, 320],
        "parameters": {"jsCode": EXTRACT_JS},
    }


COMPARE_JS = """const p = $json;
const changePct = p.lastKnownPrice ? Math.round(((p.competitorPrice - p.lastKnownPrice) / p.lastKnownPrice) * 10000) / 100 : 0;
const priceChanged = Math.abs(changePct) > 0.01;
const inStockNow = p.competitorStock === null ? true : p.competitorStock > 0;
const wasInStock = p.lastKnownStock === null ? true : p.lastKnownStock > 0;
const stockChanged = inStockNow !== wasInStock;
const outOfStock = !inStockNow;
const belowFloor = p.competitorPrice < p.floor;
const changed = priceChanged || stockChanged;
return {json: {...p,
  changePct, gapToOwn: Math.round((p.ownPrice - p.competitorPrice) * 100) / 100,
  belowFloor, priceChanged, stockChanged, changed, outOfStock, inStock: inStockNow
}};"""


def compare():
    return {
        "id": nid(), "name": "Compare", "type": "n8n-nodes-base.code",
        "typeVersion": 2, "position": [1040, 320],
        # runOnceForEachItem: $json is the current product; return ONE object (not an array).
        "parameters": {"jsCode": COMPARE_JS, "mode": "runOnceForEachItem"},
    }


def if_node(name, position, left, right, op_type):
    return {
        "id": nid(), "name": name, "type": "n8n-nodes-base.if",
        "typeVersion": 2.2, "position": position,
        "parameters": {
            "conditions": {
                "options": {"caseSensitive": True, "leftValue": "",
                            "typeValidation": "loose", "version": 2},
                "conditions": [{
                    "id": nid(), "leftValue": left, "rightValue": right,
                    "operator": {"type": op_type, "operation": "equals"},
                }],
                "combinator": "and",
            },
            "looseTypeValidation": False, "options": {},
        },
    }


AGENT_TEXT = ("={{ '<context>You are a pricing analyst for a small shop. Recommend ONE price action for this product.</context>'"
    " + '<task>Recommend MATCH, HOLD, CUT or WATCH as JSON.</task>'"
    " + '<input>Product: ' + $json.name + '. Your price: $' + $json.ownPrice + '. Price floor (never go below): $' + $json.floor + '. Competitor price now: $' + $json.competitorPrice + ' (was $' + $json.lastKnownPrice + ', change ' + $json.changePct + '%). Competitor stock: ' + $json.competitorStock + ' (' + $json.availability + '). Below floor: ' + $json.belowFloor + '. Out of stock: ' + $json.outOfStock + '.</input>'"
    " + '<format>Return ONLY this JSON, no other text: {\"action\": \"MATCH\", \"recommendedPrice\": 9.99, \"reason\": \"one sentence\"}.</format>'"
    " + '<rules>MATCH means set your price to the competitor price (only when it is above your floor). CUT means go below the competitor price but NEVER below the floor. HOLD means keep your price. If the competitor is out of stock, action is WATCH with recommendedPrice = your own price. If the competitor price is below your floor, action is HOLD with recommendedPrice = your own price and the reason must say the floor blocks a match. If the competitor raised its price above yours, action is HOLD and the reason must note the headroom. recommendedPrice must be a number with 2 decimals. Never recommend a price below the floor. Never invent a price.</rules>' }}")


def agent():
    return {
        "id": nid(), "name": "Recommend Action",
        "type": "@n8n/n8n-nodes-langchain.agent",
        "typeVersion": 3.1, "position": [1560, 160],
        "parameters": {
            "promptType": "define", "text": AGENT_TEXT,
            "options": {"systemMessage": "You are a pricing analyst for a small shop. Return ONLY the JSON object in the requested format — no other text, no markdown. Never recommend a price below the floor."},
        },
    }


def groq():
    return {
        "id": nid(), "name": "Groq Chat Model",
        "type": "@n8n/n8n-nodes-langchain.lmChatGroq",
        "typeVersion": 1, "position": [1820, 80],
        "parameters": {"model": "openai/gpt-oss-120b",
                       "options": {"temperature": 0.3, "maxTokensToSample": 8000}},
        "credentials": {"groqApi": {"id": "7JX1ltl0qs1xrSEY", "name": "Groq account"}},
    }


PARSE_REC_JS = """// The AI Agent outputs {output: '<json>'} only — recover the product via paired item.
const product = $('Compare').item.json;
const raw = $json.output;
let rec = null;
let text = '';
if (raw && typeof raw === 'object') { rec = raw; text = JSON.stringify(raw); }
else if (typeof raw === 'string') {
  text = raw.trim().replace(/^```(?:json)?\\s*/i, '').replace(/\\s*```$/, '').trim();
  try { rec = JSON.parse(text); }
  catch (e) {
    const m = text.match(/\\{[\\s\\S]*\\}/);
    if (m) { try { rec = JSON.parse(m[0]); } catch (e2) { rec = null; } }
  }
}
const validActions = ['MATCH', 'HOLD', 'CUT', 'WATCH'];
let action = (rec && validActions.includes(rec.action)) ? rec.action : 'HOLD';
let price = (rec && typeof rec.recommendedPrice === 'number' && isFinite(rec.recommendedPrice)) ? rec.recommendedPrice : product.ownPrice;
// DETERMINISTIC margin guard — the floor is enforced in code, not just in the prompt.
if (price < product.floor) price = product.floor;
if (product.outOfStock) { action = 'WATCH'; price = product.ownPrice; }
if (product.belowFloor) { action = 'HOLD'; price = product.ownPrice; }
const reason = (rec && rec.reason) ? String(rec.reason) : 'AI output unparseable — held at own price.';
return {json: {...product, action, recommendedPrice: Math.round(price * 100) / 100, reason, aiRaw: text}};"""


def parse_rec():
    return {
        "id": nid(), "name": "Parse Recommendation", "type": "n8n-nodes-base.code",
        "typeVersion": 2, "position": [1820, 160],
        "parameters": {"jsCode": PARSE_REC_JS, "mode": "runOnceForEachItem"},
    }


HOLD_JS = """return {json: {...$json,
  action: 'HOLD', recommendedPrice: $json.ownPrice,
  reason: $json.outOfStock
    ? 'Still out of stock at the competitor — watch, do not chase a price that is not buyable.'
    : 'No price change since the last check — hold, no false alarm.'
}};"""


def hold():
    return {
        "id": nid(), "name": "HOLD — No Change", "type": "n8n-nodes-base.code",
        "typeVersion": 2, "position": [1560, 480],
        "parameters": {"jsCode": HOLD_JS, "mode": "runOnceForEachItem"},
    }


def merge():
    return {
        "id": nid(), "name": "Merge", "type": "n8n-nodes-base.merge",
        "typeVersion": 3, "position": [2080, 320],
        "parameters": {"mode": "append", "numberInputs": 2, "options": {}},
    }


BUILD_REPORT_JS = """const items = $input.all().map(x => x.json);
const today = (items[0] && items[0].today) || new Date().toISOString().slice(0, 10);
const trigger = (items[0] && items[0].trigger) || 'schedule';
items.sort((a, b) => (a.name || '').localeCompare(b.name || ''));
const rows = items.map(it => {
  const showPrice = (it.action === 'MATCH' || it.action === 'CUT') ? ' @ $' + it.recommendedPrice.toFixed(2) : '';
  return '<tr><td>' + it.name + '</td><td>$' + it.competitorPrice.toFixed(2) + '</td><td>' + (it.changePct > 0 ? '+' : '') + it.changePct + '%</td><td>$' + it.ownPrice.toFixed(2) + '</td><td>$' + it.floor.toFixed(2) + '</td><td><b>' + it.action + '</b>' + showPrice + '</td><td>' + it.reason + '</td></tr>';
}).join('');
const counts = {};
items.forEach(it => { counts[it.action] = (counts[it.action] || 0) + 1; });
const summary = Object.entries(counts).map(([a, c]) => c + ' ' + a).join(', ');
const html = '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Competitor Price Watch — ' + today + '</title><style>body{font-family:Arial,sans-serif;margin:32px;color:#222}table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccc;padding:8px;text-align:left}th{background:#f2f2f2}</style></head><body><h1>Competitor Price Watch — ' + today + '</h1><p>' + items.length + ' products checked. ' + summary + '.</p><table><tr><th>Product</th><th>Competitor</th><th>Change</th><th>Your price</th><th>Floor</th><th>Action</th><th>Why</th></tr>' + rows + '</table><p>Demo watchlist: public demo-store APIs (dummyjson / fakestoreapi), not real retailer storefronts. Prices fetched live at check time.</p></body></html>';
const reportItems = items.map(it => ({name: it.name, url: it.url, competitorPrice: it.competitorPrice, changePct: it.changePct, ownPrice: it.ownPrice, floor: it.floor, action: it.action, recommendedPrice: it.recommendedPrice, reason: it.reason}));
const s = $getWorkflowStaticData('global');
s.latestReport = {html, generatedAt: today, items: reportItems};
return [{json: {html, report: {generatedAt: today, items: reportItems}, trigger, today}}];"""


def build_report():
    return {
        "id": nid(), "name": "Build Report", "type": "n8n-nodes-base.code",
        "typeVersion": 2, "position": [2340, 320],
        "parameters": {"jsCode": BUILD_REPORT_JS},
    }


def respond_report():
    return {
        "id": nid(), "name": "Respond — Price Report",
        "type": "n8n-nodes-base.respondToWebhook",
        "typeVersion": 1.1, "position": [2860, 160],
        "parameters": {
            "respondWith": "text", "responseBody": "={{ $json.html }}",
            "options": {"responseHeaders": {"entries": [
                {"name": "Content-Type", "value": "text/html; charset=utf-8"}]}},
        },
    }


def conn(node, index=0):
    return {"index": index, "node": node, "type": "main"}


def main():
    nodes = [
        sticky(),
        schedule_trigger(),
        load_products(),
        webhook_check(),
        webhook_board(),
        read_snapshot(),
        respond_board(),
        http_fetch(),
        extract_price(),
        compare(),
        if_node("IF Price Changed?", [1300, 320], "={{ $json.changed }}", True, "boolean"),
        agent(),
        groq(),
        parse_rec(),
        hold(),
        merge(),
        build_report(),
        if_node("Route Report", [2600, 320], "={{ $json.trigger }}", "webhook", "string"),
        respond_report(),
    ]
    by_name = {n["name"]: n["name"] for n in nodes}
    connections = {
        "Schedule Trigger": {"main": [[conn("Load Products")]]},
        "Check Prices": {"main": [[conn("Load Products")]]},
        "Load Products": {"main": [[conn("Fetch Competitor Page")]]},
        "Price Board": {"main": [[conn("Read Snapshot")]]},
        "Read Snapshot": {"main": [[conn("Respond — Price Board")]]},
        "Fetch Competitor Page": {"main": [[conn("Extract Price")]]},
        "Extract Price": {"main": [[conn("Compare")]]},
        "Compare": {"main": [[conn("IF Price Changed?")]]},
        "IF Price Changed?": {"main": [[conn("Recommend Action")], [conn("HOLD — No Change")]]},
        "Recommend Action": {"main": [[conn("Parse Recommendation")]]},
        "Parse Recommendation": {"main": [[conn("Merge", 0)]]},
        "HOLD — No Change": {"main": [[conn("Merge", 1)]]},
        "Merge": {"main": [[conn("Build Report")]]},
        "Build Report": {"main": [[conn("Route Report")]]},
        "Route Report": {"main": [[conn("Respond — Price Report")], []]},
        "Groq Chat Model": {"ai_languageModel": [[
            {"index": 0, "node": "Recommend Action", "type": "ai_languageModel"}]]},
    }
    wf = {
        "active": False,
        "connections": connections,
        "name": "AI Competitor Price Watcher",
        "nodes": nodes,
        "pinData": {},
        "settings": {"executionOrder": "v1"},
    }
    with open(OUT, "w") as f:
        json.dump(wf, f, indent=1)
    print(f"wrote {OUT} ({len(nodes)} nodes)")


if __name__ == "__main__":
    main()
