## 🌐 [Read this in English 👉 click here](README.md)

# HistoryCart — 살 이유가 생기면, 다음 장바구니가 준비돼 있습니다

**2026 LangChain Personal Agent Hackathon** 제출작이며, **LangChain Deep Agents**로 만들었습니다.

> 주제: *시키지 않아도 해야 할 일을 알아차리고, 다음에 필요한 것을 미리 준비할 수 있는가?*

## 데모 영상

### 1. 제품 소개: 장 보는 사람에게 무엇을 해 주는지 (LangChain Deep Agents 버전)

미리 챙긴 장바구니, 66가지 요청, 구매 패턴, 값이 바뀔 때만 말하는 지켜보기, 승인과 예산.

**한국어 (2분 59초)**

https://github.com/user-attachments/assets/6bf6d40a-109f-4fbf-87de-5522fb5ae181

**영어 (2분 19초)**

https://github.com/user-attachments/assets/f6526333-b3d0-4b29-addf-43a086c6fbeb

### 2. 오케스트레이션 상세: 안에서 어떻게 돌아가는지 (LangChain 없이 직접 만든 버전)

에이전트 역할 13가지, 실행 방식 5가지, 실행 순서, 기억, 검증, 실행 제한을 그림으로 설명합니다(2분쯤부터).

**한국어 (6분 23초)**

https://github.com/user-attachments/assets/8e59f93b-ba9a-4613-930b-97ee259300a6

**영어 (6분 3초)**

https://github.com/user-attachments/assets/7e313c17-6dc7-4c31-a041-00fc8ccf1381

**함께 보기:** [LangChain 없이 만든 HistoryCart](https://github.com/sihunwang-skala/grocery-agent-py), 직접 만든 오케스트레이터 버전 ([바로 써 보기](https://historycart-agent.onrender.com/))

**세 가지 원칙**

1. **소음이 아니라 변화.** 고객에게 중요한 새 소식이 있을 때만 말합니다.
2. **알림이 아니라 준비.** 알려 드릴 때는 이미 목록을 만들고, 대신할 상품을 찾고, 예산까지 확인해 둡니다.
3. **결정은 고객이.** 승인 없이는 아무 일도 일어나지 않고, 모든 과정을 확인할 수 있습니다.

## 문제와 사용자

**누구:** 몇 주마다 같은 간편식과 식료품을 사지만 가격까지 챙길 시간은 없는 바쁜 직장인. 데모는 가상 인물 *hyewon*을 따라가며, 가상 인물 네 명이 더 있습니다.

**덜어 주는 일:** 곧 떨어질 상품 기억하기, 늘 사던 상품이 비싸진 것 알아차리기, 괜찮은 대체 상품 찾기, 예산이 바뀌면 목록 다시 짜기.

| 전 | 후 |
|---|---|
| 앱을 열고, 가격을 비교하고, 언제 무엇을 샀는지 떠올립니다 | 변화가 생기면 Agent가 기록을 확인해, 한 번 누르면 승인되는 목록을 준비합니다 |
| 행사마다 울리는 알림 | 결정할 것이 있을 때만 오는 메시지 |

## 작동 방식

```
watch / event ─► ledger + gate (code, no model) ─► Deep Agent (read tools) ─► validation (code)
                        │ silent / correction                                      │
                        ▼                                                          ▼
                     recorded                                     interrupt: customer approves ─► execute once
```

1. **장부** (`server/deep/watch.py`): 지난번에 본 값입니다. 처음 볼 때는 조용히 기준만 잡고, 달라진 것만 사건이 됩니다.
2. **문지기** (`server/deep/events.py`): 형식 확인, 중복 차단, 제외 상품, "최근에 삼", 변화 기준, 하루 상한. 모두 모델을 부르지 않습니다.
3. **Deep Agent** (`server/deep/agent.py`): `create_deep_agent`에 읽기·준비 Tool 13개를 주고, 정해진 형식으로 결정을 받습니다.
4. **검증** (`server/deep/draft.py`): 상품 번호, 제외 상품, 거절한 대체품, 수량, 예산을 코드가 다시 확인합니다. Tool 결과에 근거가 없는 금액은 지웁니다.
5. **승인** (`server/deep/pipeline.py`): LangGraph `interrupt`와 SQLite checkpoint. 모델에게는 실행 Tool이 없습니다.
6. **알림 단계:** `now`(급함), `digest`(다음 브리핑), `silent`(기록만).
7. **브리핑** (`server/deep/briefing.py`): 급하지 않은 제안은 하나의 목록으로 묶습니다(모델 호출 없음). 요청할 때, 또는 정해 둔 시각 뒤에 앱을 열 때 만듭니다(`AGENT_BRIEFING_HOURS`, 기본 8,13,18). 앱 밖으로는 보내지 않고, 쌓인 것이 없으면 조용합니다.

매주 사거나 필수로 표시한 상품은 더 꼼꼼히 봅니다. 가격 변화 기준이 절반으로 줄어듭니다. 지켜보기 화면에서는 필수 상품(꼭 사기)과 작년 이맘때 산 상품(작년 이맘때 구매)에 표시를 붙여 위쪽에 보여 줍니다.

자세한 내용: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## Deep Agents가 하는 일

사건이나 요청을 이해하고, 어떤 기록을 볼지 정하고, Tool을 부르고, 대안을 비교하고, 제안 목록을 만들어(`prepare_shopping_list`) 설명합니다. 계획 기능(`write_todos`)을 쓸 수 있습니다. Deep Agents의 파일·셸·하위 Agent Tool은 이 Agent에게 **주지 않습니다**(코드로 막고 테스트합니다). Agent는 하나이며 하위 Agent는 없습니다.

## 말로 할 수 있는 것

대화 화면의 아이디어 탭에 바로 쓸 수 있는 요청 66가지가 예시 답과 함께 있습니다. 장보기 준비 12, 목록 고치기 6, 절약 11, 가격 5, 구매 기록 11, 취향 설정 9, 시장·식비 4, 가족 식사 4, 재료·영양 4. 전체 상품(2,467개), 상품별 구매 패턴 화면(마지막 구매, 주기, 올해와 작년 비교, 가격 변화), 고객이 대화로 적는 정보 최대 12가지도 볼 수 있습니다.

## 관리자 콘솔

`/admin` 또는 내 정보 → 관리자 콘솔: 전체 현황, 실행 기록, 시나리오 실험, 데이터와 평가(등록 현황, 범위, Tool 상태, 비교 실험), 사용자. 함께 들어 있는 예시 실행 기록은 이전 오케스트레이터로 남긴 것입니다("이전부터 있던 것과 새로 만든 것" 참고).

## LangChain Tool

`get_purchase_history`, `get_purchase_frequency`, `get_user_preferences`, `get_product_details`, `search_products`, `get_current_price`, `get_price_history`, `compare_unit_prices`, `find_substitutes`, `calculate_budget`, `prepare_shopping_list`, `retrieve_previous_decisions`, `retrieve_event_context`. 각각 기존 업무 함수를 감싸며, 코드에서 사용자 한 명에게 고정되어 있어 다른 사용자를 지정할 수 있는 값이 없습니다.

## 사건

`price_increase`, `price_decrease`, `purchase_cycle_due`, `seasonal_opportunity`, `availability_change`, `preference_update`, `budget_change`, `recommendation_resolved`.
항목: `event_id, event_type, user_id, product_id, occurred_at, previous_value, current_value, source, event_version`.
결과: `ACTION_REQUIRED, PREPARE_RECOMMENDATION, WAIT, NO_ACTION, APPROVAL_REQUIRED`.

## 개인화와 기억

| 종류 | 저장 위치 | 기준 |
|---|---|---|
| 대화 | LangGraph checkpointer | `thread_id` |
| 예산, 가구, 거절한 대체품, 결정, 승인한 목록 | Agent 기억 | `user_id` |
| 제외(계속)와 건너뛰기(잠시), 선호 브랜드 | 기존 선호 저장소 | 세션 + 사용자 |
| 구매 기록 | 데모 데이터 | `user_id` |

## 안전

승인, 수정, 거절, 취소가 됩니다. 승인은 사용자·세션·보여 준 내용의 해시에 묶입니다. 고친 제안은 다시 승인해야 하고, 거절하거나 취소한 것은 실행되지 않으며, 두 번 승인해도 한 번만 처리합니다. 가격이 또 바뀌면 이전 제안은 거둡니다. 모델이나 Tool이 실패하면 아무것도 준비하지 않습니다. 주문이나 결제는 하지 않으며, "실행"은 승인한 목록을 저장합니다.

## 실행 방법

Python 3.11 이상, Node 22 이상이 필요합니다.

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
`.env`에 `OPENAI_API_KEY`를 넣은 뒤:
```bash
.venv/bin/python -m uvicorn server.app:app --port 8787
```

- 지켜보기 화면: http://localhost:8787/agent?user=hyewon
- 대화 화면: http://localhost:8787/?user=hyewon

### 따라 해 보기

1. **지금 확인**을 두 번: 첫 번째는 지켜보기를 시작하고, 두 번째는 할 말이 없다고 답합니다.
2. **값이 오른 상태로 확인**: Agent가 조사한 뒤 승인을 기다립니다.
3. 같은 사건을 다시 보냅니다(시나리오 **같은 사건이 다시 도착**): 조용합니다.
4. **거절**한 뒤 다시 실행: 거절한 대체품은 다시 권하지 않습니다.
5. **장보기 예산을 줄임**: 목록이 달라집니다.

### 환경 변수

`OPENAI_API_KEY`, `AI_PROVIDER` (openai), `MODEL_NAME`, `MODEL_REASONING`, `AGENT_RUNTIME` (deep | legacy), `EVENT_PRICE_CHANGE` (0.1), `AGENT_DAILY_BUDGET` (100), `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`.

## LangSmith

`LANGSMITH_TRACING=true`와 키를 넣으면 사건 하나가 trace 하나로 남습니다(graph → gate → Deep Agent → 모델·Tool 호출 → 검증 → 승인). 사건 종류, 사건 번호, 데모 사용자 번호가 태그로 붙습니다. 키가 없어도 같은 흐름이 실행 기록(입력, 이전 상태, 근거, Tool 호출, 결정, 결과)에 남습니다.

## 평가와 기록

방법과 결과: [docs/EVALUATION.md](docs/EVALUATION.md). 실제 모델 실행 기록: [docs/execution-records/](docs/execution-records/). 다시 실행(모델 호출 비용이 듭니다):

```bash
.venv/bin/python -m scripts.evaluate_agent
```
```bash
.venv/bin/python -m pytest -q
```

## 예시 데이터

`data/demo/personas.json`(구매 기록이 있는 가상 고객 다섯 명), `data/snapshots/`(상품 목록), `data/official/`(공공 가격 조사).

## 이전부터 있던 것과 새로 만든 것

| | |
|---|---|
| **이전부터 있던 것** | 구매 패턴 분석, 가격·단위가격 계산, 대체 상품, 예산 최적화, 선호 저장소, 코드 검증, 대화 화면, 직접 만든 오케스트레이터 |
| **이번 제출을 위해 만든 것** | `server/deep/`(Deep Agent, LangChain Tool, LangGraph 흐름, 장부, 문지기, 승인, 기억), Agent 화면, 사건 시나리오, 평가 실행기 |
| **바꾼 것** | 대화가 Deep Agent로 돌아갑니다(짧은 명령은 여전히 코드가 처리). `AGENT_RUNTIME=legacy`는 이전 오케스트레이터를 실행하며, 비교와 관리자 사건 경로를 위해 남겼습니다 |

## 앞으로

장부에 실시간 가격 연결, 앱 밖으로 브리핑 전달, 실제 계정, 승인 뒤 주문 연결.

## 제출 파일

`submission/description.pdf`(10쪽, 한국어), `submission/demo.mp4`(3분 이내, 합성 한국어 음성, 한국어 자막, 대본 `docs/NARRATION.md`), 영어판 `submission/demo_en.mp4`(영어 음성·제목·자막, 대본 `docs/NARRATION.en.md`, `python -m scripts.make_video_en`으로 다시 생성). 음성: [elevenlabs.io](https://elevenlabs.io). `python -m scripts.make_submission`은 `docs/screens/`의 화면으로 PDF와 무음 영상을 다시 만듭니다.
