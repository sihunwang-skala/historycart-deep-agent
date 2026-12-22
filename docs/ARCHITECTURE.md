# Architecture

## Components

```mermaid
flowchart LR
  subgraph Code[Deterministic code]
    W[Ledger] --> G[Event gate]
    V[Validation] 
    A[Action states]
  end
  subgraph LG[LangGraph]
    I[interrupt + checkpoint]
  end
  subgraph DA[Deep Agents]
    M[Model] <--> T[LangChain tools]
  end
  G --> DA --> V --> I --> A
  T --> B[(Existing business functions and data)]
```

| Concern | Controlled by |
|---|---|
| What deserves attention, duplicates, corrections, budget of runs | code |
| Which records to read, comparison, proposal wording | Deep Agents |
| Reading data, preparing a list | LangChain tools over existing functions |
| Pause and resume around approval | LangGraph |
| Whether anything is executed | code |

## Event sequence

```mermaid
sequenceDiagram
  participant S as Source (watch/replay)
  participant G as Gate
  participant D as Deep Agent
  participant V as Validation
  participant U as Customer
  S->>G: event
  alt duplicate, irrelevant, bought recently, reverted price
    G-->>U: silent record (correction is told)
  else
    G->>D: event
    D->>D: read tools, prepare_shopping_list
    D->>V: draft + decision
    V->>U: proposal (interrupt)
    U->>V: approve / edit / reject / cancel
    V->>V: re-check, execute once
  end
```

## Deep Agent execution

`create_deep_agent(model, tools, system_prompt, response_format=ToolStrategy(AgentDecision), middleware=[allowlist, model-call limit 10, tool-call limit 20])`. Tools are created per run and closed over the user and session.

## State

| State | Store |
|---|---|
| Graph checkpoints (pending approvals, chat threads) | `var/agent/checkpoints.sqlite` |
| Events seen, ledger, actions, execution records, memory | `var/agent/*.json` |
| Preferences | `var/feedback.json` |

## Approval states

`PENDING → APPROVED → EXECUTED | FAILED`, `PENDING → EDITED → APPROVED`, `PENDING|EDITED → REJECTED | CANCELLED`. A change of state checks the previous state and the content hash under one lock.

## Reliability

Model timeout 90 s with one retry, event timeout 180 s, limits on model and tool calls, daily run budget, per-client rate limit, per-session lock. A failed run removes its duplicate mark so the event can be sent again. A failed tool returns an error message to the model and is recorded as failed.

## Observability

LangSmith tracing through the official environment variables; run name `historycart-event:<type>`; metadata `execution_id, event_id, user_id, thread_id`; the browser session id is not sent.
