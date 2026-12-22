## 🌐 [한국어로 읽기 (Korean) 👉 여기를 누르세요](README.ko.md)

# HistoryCart — your next grocery cart, ready when there is a reason to buy

Submission for the **2026 LangChain Personal Agent Hackathon**, built on **LangChain Deep Agents**.

> Theme: *can the agent recognize what needs doing without being asked, and prepare the next useful step?*

## Demo videos

### 1. Product tour: what it does for the shopper (LangChain Deep Agents version)

A prepared shopping list, 66 requests, purchase patterns, a quiet watch that speaks up on a price change, approval and budget.

**English (2:19)**

https://github.com/user-attachments/assets/f6526333-b3d0-4b29-addf-43a086c6fbeb

**Korean (2:59)**

https://github.com/user-attachments/assets/6bf6d40a-109f-4fbf-87de-5522fb5ae181

### 2. Orchestration in detail: how it works inside (our own orchestrator, without LangChain)

13 agent roles, 5 ways of running a request, scheduling, memory, validation and execution limits, explained with diagrams from about 2:00.

**English (6:03)**

https://github.com/user-attachments/assets/7e313c17-6dc7-4c31-a041-00fc8ccf1381

**Korean (6:23)**

https://github.com/user-attachments/assets/8e59f93b-ba9a-4613-930b-97ee259300a6

**Also see:** [HistoryCart without LangChain](https://github.com/sihunwang-skala/grocery-agent-py), our own orchestrator ([try it online](https://historycart-agent.onrender.com/))

**Three rules**

1. **Change, not noise.** The agent speaks up only when something new matters to this customer.
2. **Ready, not just alerted.** By the time you hear from it, the list is built, the alternative is found and the budget is checked.
3. **Yours to decide.** Nothing happens without your approval, and you can inspect every step.

## Problem and user

**Who:** a busy working adult who buys the same ready meals and staples every few weeks and has no time to track prices. The demo follows the persona *hyewon*; four more are included, all synthetic.

**What it takes off your plate:** remembering what is running low, noticing when a usual product gets more expensive, finding an acceptable alternative, and rebuilding the list when the budget changes.

| Before | After |
|---|---|
| You open the shop, compare prices and try to remember what you bought and when | When something changes, the agent checks your records and has a list ready for one-click approval |
| An alert for every promotion | A message only when there is something to decide |

## How it works

```
watch / event ─► ledger + gate (code, no model) ─► Deep Agent (read tools) ─► validation (code)
                        │ silent / correction                                      │
                        ▼                                                          ▼
                     recorded                                     interrupt: customer approves ─► execute once
```

1. **Ledger** (`server/deep/watch.py`): what was seen last. The first look is a silent baseline; only a difference becomes an event.
2. **Gate** (`server/deep/events.py`): schema check, duplicate suppression, exclusions, "bought recently", change threshold, daily budget. None of these call a model.
3. **Deep Agent** (`server/deep/agent.py`): `create_deep_agent` with 13 read/prepare tools and a structured decision.
4. **Validation** (`server/deep/draft.py`): product ids, exclusions, rejected substitutes, quantities and budget are re-checked by code. An amount with no source in a tool result is removed.
5. **Approval** (`server/deep/pipeline.py`): a LangGraph `interrupt` with a SQLite checkpoint. The model has no execute tool.
6. **Notification level:** `now` (urgent), `digest` (next briefing), `silent` (recorded only).
7. **Briefing** (`server/deep/briefing.py`): waiting non-urgent proposals are merged into one list (no model call). It is assembled on request, or when the app is opened after a scheduled hour (`AGENT_BRIEFING_HOURS`, default 8,13,18). Nothing is pushed outside the app. An empty queue stays silent.

Products you buy weekly or mark as essential are watched more closely: the price threshold is halved. On the watch screen, products marked essential (꼭 사기) and products bought around this time last year (작년 이맘때 구매) are labelled and listed near the top.

More: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## What Deep Agents does

Understands the event or request, decides which records to read, calls the tools, compares alternatives, composes the proposed list (`prepare_shopping_list`) and explains it. Planning (`write_todos`) is available. Deep Agents' file, shell and sub-agent tools are **not** given to this agent (enforced in code and tested). One agent; no sub-agents.

## What you can ask

66 ready-made requests in the chat (아이디어 tab), each with an example answer: shopping prep 12, list editing 6, saving 11, prices 5, purchase history 11, taste settings 9, market and food spending 4, family meals 4, ingredients and nutrition 4. The app also shows the full catalogue (2,467 products), a pattern screen per product (last purchase, cycle, this year against last year, price change) and up to 12 kinds of information the customer types in the chat.

## Admin console

At `/admin`, or 내 정보 → 관리자 콘솔: overview, execution traces, scenario lab, data and evaluation (registry, coverage, tool monitoring, benchmark) and users. The example execution traces shipped with it were recorded with the former orchestrator (see "Existing and new").

## LangChain tools

`get_purchase_history`, `get_purchase_frequency`, `get_user_preferences`, `get_product_details`, `search_products`, `get_current_price`, `get_price_history`, `compare_unit_prices`, `find_substitutes`, `calculate_budget`, `prepare_shopping_list`, `retrieve_previous_decisions`, `retrieve_event_context`. Each wraps an existing business function, is bound to one user in code, and has no parameter that can name another user.

## Events

`price_increase`, `price_decrease`, `purchase_cycle_due`, `seasonal_opportunity`, `availability_change`, `preference_update`, `budget_change`, `recommendation_resolved`.
Fields: `event_id, event_type, user_id, product_id, occurred_at, previous_value, current_value, source, event_version`.
Outcomes: `ACTION_REQUIRED, PREPARE_RECOMMENDATION, WAIT, NO_ACTION, APPROVAL_REQUIRED`.

## Personalization and memory

| Kind | Where | Key |
|---|---|---|
| Conversation | LangGraph checkpointer | `thread_id` |
| Budget, household, rejected substitutes, decisions, approved list | agent memory | `user_id` |
| Exclusions (permanent) and skips (temporary), preferred brands | existing preference store | session + user |
| Purchase history | demo data | `user_id` |

## Safety

Approve, edit, reject, cancel. Approval is tied to the user, the session and a hash of the shown content; an edited proposal needs a new approval; a rejected or cancelled one can never run; a second approval does nothing. A newer price withdraws the older proposal. A model or tool failure prepares nothing. Nothing is ordered or paid: "execute" saves the approved list.

## Run it

Requires Python 3.11+, Node 22+.

```bash
python3 -m venv .venv
```
```bash
.venv/bin/pip install -r requirements.txt
```
```bash
npm ci && npm run build
```
```bash
cp .env.example .env
```
Put `OPENAI_API_KEY` into `.env`, then:
```bash
.venv/bin/python -m uvicorn server.app:app --port 8787
```

- Watch screen: http://localhost:8787/agent?user=hyewon
- Chat: http://localhost:8787/?user=hyewon

### Demo

1. **지금 확인** twice: the first look starts watching, the second finds nothing to say.
2. **값이 오른 상태로 확인**: the agent investigates and waits for approval.
3. Send the same event again (scenario **같은 사건이 다시 도착**): silent.
4. **거절**, then replay: the rejected substitute is not offered again.
5. **장보기 예산을 줄임**: a different list.

### Environment variables

`OPENAI_API_KEY`, `AI_PROVIDER` (openai), `MODEL_NAME`, `MODEL_REASONING`, `AGENT_RUNTIME` (deep | legacy), `EVENT_PRICE_CHANGE` (0.1), `AGENT_DAILY_BUDGET` (100), `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`.

## LangSmith

Set `LANGSMITH_TRACING=true` and a key: every event is one trace (graph → gate → Deep Agent → model and tool calls → validation → approval), tagged with event type, event id and demo user id. Without a key the same trail is in the execution records (input, previous state, evidence, tool calls, decision, outcome).

## Evaluation and records

Method and results: [docs/EVALUATION.md](docs/EVALUATION.md). Records from real model runs: [docs/execution-records/](docs/execution-records/). Re-run (paid model calls):

```bash
.venv/bin/python -m scripts.evaluate_agent
```
```bash
.venv/bin/python -m pytest -q
```

## Example data

`data/demo/personas.json` (five synthetic customers with purchase history), `data/snapshots/` (product catalogue), `data/official/` (public price survey).

## Existing and new

| | |
|---|---|
| **Existed before** | purchase-pattern analysis, price and unit-price calculation, substitutes, budget optimizer, preference store, deterministic validation, chat UI, custom orchestrator |
| **New for this submission** | `server/deep/` (Deep Agent, LangChain tools, LangGraph flow, ledger, gate, approval, memory), agent page, event scenarios, evaluation runner |
| **Changed** | chat now runs on the Deep Agent (short commands are still handled by code); `AGENT_RUNTIME=legacy` runs the former orchestrator, which is kept for comparison and for its admin event routes |

## Roadmap

Live price feed for the ledger, briefing delivery outside the app, real accounts, order hand-off after approval.

## Submission files

`submission/description.pdf` (10 pages, Korean) and `submission/demo.mp4` (under 3 minutes, synthesized Korean voice-over, Korean subtitle track; script in `docs/NARRATION.md`), plus the English version `submission/demo_en.mp4` (English voice-over, titles and subtitles; script in `docs/NARRATION.en.md`, rebuilt with `python -m scripts.make_video_en`). Voice: [elevenlabs.io](https://elevenlabs.io). `python -m scripts.make_submission` rebuilds the PDF and a silent version of the video from the screenshots in `docs/screens/`.
