# Liv Copilot: an AI agent for Bogo Liv

DevFest Pakistan '26 buildathon. Theme 01 is the hero, and Theme 02 is the stretch that closes the loop.

## 1. The idea in one line

**Snap your bill, get rewarded, get told where to save next.** A customer photographs a restaurant or retail bill. The agent reads it, checks it and credits cashback points. It then recommends the three Bogo Liv offers that best fit that customer, and it does all of this in English or Roman Urdu.

Every scan and chat also produces an anonymous **demand signal**, for example "gold members in DHA want sushi on Fridays". The merchant-side agent (Theme 02) turns those signals into campaigns the merchant approves. One product therefore serves both sides of the marketplace.

## 2. Why this wins

| Judge asks | Our answer |
|---|---|
| Is it really an agent? | Yes. Gemini chooses among about 7 tools. It is not one prompt. |
| Is it safe? | "The model decides, code does the maths." Totals, dates, points and tier rules are all checked in Python. |
| Does it fit Bogo Liv? | It uses their real mechanics: BOGO offers, membership tiers, partner merchants and cashback. |
| Is it local? | Roman Urdu, PKR, Pakistani merchants and bills. |
| Can you demo it? | One photo leads to points, then to recommendations, in under 2 minutes. |

## 3. Architecture

```
 phone/browser (single HTML page: chat + camera upload)
        |  POST /api/chat  {customer_id, message, image?}
        v
 FastAPI  ──►  Agent loop (google-genai, function calling)
                 │  model picks tools, code runs them
                 ├─ read_bill(image)        -> Gemini vision -> JSON
                 ├─ validate_bill(...)      -> pure Python rules
                 ├─ give_reward(...)        -> writes ledger
                 ├─ get_customer(id)
                 ├─ search_offers(filters)  -> tier/day/category filter in code
                 ├─ get_savings(id)
                 └─ save_interest(id, tag)  -> demand signal
        v
 data/*.json  (seeded mock data)   data/runtime/*.json (points ledger, used bills, interests)
```

**Stack**
- **Model:** Gemini, using the hackathon credits. `gemini-3.8-flash` handles chat and vision, and is set through `GEMINI_MODEL` so it can be swapped.
- **Backend:** Python 3.13, FastAPI, `google-genai` SDK, Pydantic.
- **Frontend:** one HTML file with vanilla JS. Nothing to build, and it works on a phone.
- **Data:** JSON files produced by a seeded generator, so they are reproducible. Later this moves to Postgres or Supabase.
- **Tooling:** Antigravity or Claude Code, with GitHub as the source of truth.

## 4. Agent tools

| Tool | What it does | Who decides |
|---|---|---|
| `read_bill(image)` | Gemini vision returns `{merchant_name, date, total, bill_number, items[]}` or `{unreadable: true}` | model |
| `validate_bill(...)` | Checks that the merchant exists, the bill is ≤ 7 days old, the bill number is unused and the total ≥ `min_bill` | **code** |
| `give_reward(customer_id, bill)` | 5% of the total as points (tier multiplier: classic 1×, gold 1.5×, platinum 2×) | **code** |
| `get_customer(customer_id)` | Tier, city, area, interests, points | code |
| `search_offers(category?, area?, day?, max_bill?)` | Up to 3 offers, filtered by tier and day **in code** | code filters, model ranks |
| `get_savings(customer_id)` | Total saved, redemptions and unused offers | code |
| `save_interest(customer_id, tag)` | Records a demand signal | model |

**Guardrails**
- The agent never invents a total. If the photo is unreadable it asks for a clearer one.
- Every number in a reply comes from a tool result.
- At most 3 offers per answer, and replies are 3 to 4 lines.

## 5. Data model (scripts/seed_data.py, seed = 42)

- `merchants.json`: 20 merchants with id, name, category (restaurant, cafe, salon, retail, fitness), city, area and min_bill (PKR).
- `offers.json`: 50 offers with id, merchant_id, type (bogo, percent_off, free_item), value, tier (classic, gold, platinum), days[], typical_bill and title.
- `customers.json`: 40 customers with id, name, tier, city, area, interests[] and points.
- `redemptions.json`: 300 redemptions over 90 days.
- Runtime files (git-ignored): `ledger.json`, `used_bills.json` and `interests.json`.

## 6. Build order (one flow first)

1. Seeded data, plus `GET /api/customers` so the demo can pick a user.
2. Agent loop with `get_customer` and `search_offers`. Chat works.
3. **Hero:** bill photo → `read_bill` → `validate_bill` → `give_reward` → 3 offers.
4. Chat UI with a camera button, points badge and offer cards.
5. Stretch, Theme 02: a merchant tab where `merchant_stats`, `customer_segments` (new, regular, lapsed after 30 days, big spender) and `draft_campaign` produce copy in English and Roman Urdu. Nothing is saved until the merchant types **approve**, and discounts are capped at 50%.
6. Stretch: a WhatsApp channel (see github.com/mhmzdev/hisab-whatsapp).

## 7. Two-minute demo script

1. "Hi, I'm Ayesha, gold member in Lahore." The agent greets her and shows her points.
2. "Kal dinner ke liye kuch acha batao, budget 3000" ("suggest something good for dinner tomorrow, budget 3000"). The agent returns 3 BOGO dinner offers valid tomorrow for gold members.
3. Upload a bill photo. The agent reads the merchant, total and date, validates them and adds +X points.
4. Upload the same bill again. The agent rejects it as already claimed, which shows that code enforces the rule.
5. Switch to the merchant view. "Who should I target?" The agent shows segments and drafts a campaign. The merchant types approve and the campaign is saved.

## 8. Startup view (for the pitch)

- **Problem:** members forget their offers and under-use them, and merchants cannot see demand.
- **Value for Bogo Liv:** more redemptions per member, so better retention. Bill scanning creates a cashback loop beyond BOGO. Demand signals become a paid merchant product.
- **Revenue:** a premium merchant tier for AI campaigns and audience insights, and performance fees on campaign-driven redemptions.
- **Metrics:** offers redeemed per active member, scan-to-reward success rate, repeat visits within 30 days, and campaign conversion.
- **Roadmap:** hackathon MVP, then real Bogo Liv APIs and a POS or receipt partner, then fraud checks (duplicate and edited bills), then WhatsApp and Urdu voice notes.

## 9. Rules we follow

- `.env` is never committed. Only `.env.example` lives in git.
- The model decides and code does the maths.
- Keep one working flow before adding the next one.
