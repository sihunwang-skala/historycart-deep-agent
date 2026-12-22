"""HTTP server (FastAPI). Same paths and response shapes as the former backend/server.js, so the React screens work unchanged."""
import asyncio
import json
import os
import re
from datetime import datetime, timezone
from typing import Literal, Any, Dict, List, Optional

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import chips, env, store, workers
from .observed import observed
from .access import is_admin, public_event
from .cancel import Signal
from .catalog import browse
from .claim import claim
from .data_provenance import with_data_provenance
from .orchestrator.slim import slim_event
from .orchestrator.policy import limit_code
from .data_report import data_report
from .deep import chat as deep_chat
from .deep.routes import register as register_agent
from .evidence import explain_for, holding
from . import guests
from .flow import run_steps
from .inbox import dispatcher, open_inbox
from .jsutil import js_round, now_iso, parse_ms
from .market import best_reference, price_history, search_official, store_prices
from .market_signals import apply_outlook, case_table, case_target, need_of, outlook
from .models import model_for_worker
from .notes import write_notes
from .nutrition import nutrition_of
from .orchestrator import revocations
from .orchestrator.lifecycle import move, state_of, states
from .orchestrator.orchestrator import run_price_event, run_request
from .persona_admin import analytics_of, memory_of
from .prepare import prepared_list, price_notices, upcoming
from .product_detail import product_detail
from .runs import checkpoints_of, interrupted_run, list_runs, start_run, to_resume
from .scenarios import latest_scenarios
from .session_lock import create_idempotency_store, with_session_lock
from .similar import suggestions

PORT = int(os.environ.get('PORT', 8787))
# Conversations recorded for the demo accounts; every visitor of that account sees them next to their own.
DEMO_SESSION = 'demo-history'
DAILY_RUN_BUDGET = int(os.environ.get('DAILY_RUN_BUDGET', 200))
PER_MINUTE = int(os.environ.get('RATE_LIMIT_PER_MINUTE', 6))
PROVIDER = 'claude' if os.environ.get('AI_PROVIDER') == 'claude' else 'openai'    # the OpenAI API unless Claude is asked for by name
if PROVIDER == 'openai':
    from .adapters.openai_adapter import run_worker
else:
    from .adapters.claude_adapter import run_worker

ROOT = env.ROOT
registry = json.loads((ROOT / 'data' / 'registry.json').read_text('utf8'))
evidence = json.loads((ROOT / 'data' / 'evidence.json').read_text('utf8'))

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
state = {'stopping': False, 'hits': {}, 'budget': {'day': '', 'used': 0}}
requests_seen = create_idempotency_store()
BAD = '요청 형식이 올바르지 않아요.'


class Fail(Exception):
    def __init__(self, status, error):
        self.status, self.error = status, error


@app.exception_handler(Fail)
async def _fail(_req, exc):
    return JSONResponse({'error': exc.error}, status_code=exc.status)


@app.exception_handler(Exception)
async def _any(_req, exc):
    print('error:', repr(exc))
    return JSONResponse({'error': '잠시 문제가 생겼어요.'}, status_code=500)


@app.middleware('http')
async def _headers(request: Request, call_next):
    response = await call_next(request)
    response.headers['x-content-type-options'] = 'nosniff'
    response.headers['referrer-policy'] = 'strict-origin-when-cross-origin'
    response.headers['x-frame-options'] = 'SAMEORIGIN'
    # The page names its hashed scripts and styles, so a browser must ask again or it keeps showing the old screen.
    if response.headers.get('content-type', '').startswith('text/html'):
        response.headers['cache-control'] = 'no-cache'
    return response


def client_ip(request):
    fwd = request.headers.get('x-forwarded-for')
    if fwd:
        return fwd.split(',')[-1].strip()
    return request.client.host if request.client else ''


def limit(request):
    now = datetime.now(timezone.utc).timestamp() * 1000
    recent = [t for t in state['hits'].get(client_ip(request), []) if now - t < 60_000]
    day = now_iso()[:10]
    if state['budget']['day'] != day:
        state['budget'] = {'day': day, 'used': 0}
    if len(recent) >= PER_MINUTE:
        raise Fail(429, '요청이 많아요. 잠시 후 다시 시도해 주세요.')
    if state['budget']['used'] >= DAILY_RUN_BUDGET:
        raise Fail(429, '오늘 사용할 수 있는 실행 횟수를 모두 썼어요.')
    state['hits'][client_ip(request)] = [*recent, now]
    state['budget']['used'] += 1


def valid_session(i):
    # DEMO_SESSION holds the recorded demo conversations every visitor reads, so nobody may write or act as it
    return isinstance(i, str) and i != DEMO_SESSION and re.fullmatch(r'[a-z0-9-]{8,64}', i, re.I) is not None


def admin(request):
    if not is_admin(request):
        raise Fail(401, '관리자 인증이 필요해요.')


def can_view(request):
    return os.environ.get('PUBLIC_ADMIN_VIEW') != 'false' or is_admin(request)


def view(request):
    if not can_view(request):
        admin(request)


async def body_of(request):
    raw = await request.body()
    if len(raw) > 10 * 1024:
        raise Fail(413, BAD)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        raise Fail(400, BAD)
    return data if isinstance(data, dict) else {}


def with_image(offer):
    product = store.get_product(offer['productId'])
    return {**offer, 'imageUrl': product.get('imageUrl'), 'category': product.get('category')}


def _offer_view(pid):
    return with_image(store.offer(pid))


# ---- streaming one orchestrator run -------------------------------------------------------------
async def stream(request, meta, execute):
    if state['stopping']:
        raise Fail(503, '서버를 다시 시작하는 중이에요. 잠시 후 다시 시도해 주세요.')
    full = is_admin(request)
    header = request.headers.get('idempotency-key')
    key = f"{meta['sessionId']}:{meta['userId']}:{header}" if header and re.fullmatch(r'[\w-]{8,80}', header) else None
    earlier = requests_seen.claim(key) if key else None
    if earlier and earlier['status'] == 'running':
        raise Fail(409, '같은 요청을 이미 처리하고 있어요.')

    def sse(event):
        return f'data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n'
    headers = {'cache-control': 'no-cache', 'connection': 'keep-alive', 'x-accel-buffering': 'no'}
    if earlier:
        async def again():
            yield sse(earlier['final'] if full else public_event(earlier['final']))
        return StreamingResponse(again(), media_type='text/event-stream', headers=headers)
    queue = asyncio.Queue()
    cancel = Signal()
    box = {'final': None, 'record': None}

    def send(event):
        traced = slim_event(with_data_provenance(event))
        if box['record']:
            box['record'](traced)
        if traced['type'] in ('done', 'failed'):
            box['final'] = traced
        queue.put_nowait(traced if full else public_event(traced))

    async def work():
        try:
            async def inner():
                box['record'] = start_run(**meta)
                cancel.throw_if_aborted()
                return await execute(send, cancel)
            await with_session_lock(f"{meta['sessionId']}:{meta['userId']}", inner)
        except asyncio.CancelledError:
            raise
        except BaseException as error:
            print('run error:', repr(error))
            code = limit_code(error) if getattr(error, 'errorType', None) else 'run_error'
            send({'type': 'failed', 'status': 'cancelled' if code == 'user_cancel' else 'failed', 'code': code,
                  'next': 'retry', 'error': str(error), 'at': now_iso()})
        finally:
            if key:
                requests_seen.finish(key, box['final'])
            queue.put_nowait(None)
    task = asyncio.ensure_future(work())

    async def gen():
        try:
            while True:
                event = await queue.get()
                if event is None:
                    break
                yield sse(event)
        finally:
            if not task.done():
                cancel.abort()  # closing the page cancels the work still to be done
    return StreamingResponse(gen(), media_type='text/event-stream', headers=headers)


register_agent(app, lambda r: limit(r), body_of, valid_session, Fail)


# ---- health and accounts --------------------------------------------------------------------------
KEY_NAME = 'OPENAI_API_KEY' if PROVIDER == 'openai' else 'ANTHROPIC_API_KEY'
inbox_file = os.environ.get('INBOX_FILE') or str(ROOT / 'var' / 'inbox.jsonl')


@app.get('/api/health')
async def health():
    body = {'ok': not state['stopping'], 'ready': not state['stopping'] and bool(os.environ.get(KEY_NAME)), 'events': queue.status(), 'agents': states()}
    return JSONResponse(body, status_code=503 if state['stopping'] else 200)


@app.get('/api/accounts')
async def accounts():
    return [{'id': p['id'], 'name': p['name'], 'summary': p.get('summary')} for p in store.personas]


def _with_talk(choices):
    answers = {r['id']: (next((e for e in r['events'] if e.get('type') == 'done'), None) or {}).get('result', {}).get('answer') for r in list_runs()}
    return [{**c, 'answer': answers.get(c.get('runId'))} for c in choices]


@app.get('/api/users/{user_id}/home')
async def home(user_id: str, request: Request):
    persona = store.get_persona(user_id)
    session_id = request.query_params.get('sessionId')
    if not persona or not valid_session(session_id):
        raise Fail(404, 'unknown user')
    uid = persona['id']
    patterns = {p['productId']: p for p in store.patterns(uid)}
    return {
        'user': {'id': uid, 'name': persona['name']}, 'today': store.TODAY,
        'items': [{**i, 'market': best_reference(i['original']['name']), 'evidence': explain_for(uid, i['original']['productId'])}
                  for i in (apply_outlook(x, session_id, uid) for x in prepared_list(session_id, uid))],
        'holding': [{**n, 'outlook': outlook(n['productId'], 'recent'), 'product': _offer_view(n['productId'])} for n in holding(session_id, uid)],
        'priceNotices': [{**n, 'product': _offer_view(n['productId'])} for n in price_notices(session_id, uid)],
        'upcoming': [{**n, 'evidence': explain_for(uid, n['productId']), 'outlook': outlook(n['productId'], need_of(patterns.get(n['productId']))), 'product': _offer_view(n['productId'])}
                     for n in upcoming(session_id, uid)],
        'similar': [{**n, 'product': _offer_view(n['productId'])} for n in suggestions(session_id, uid)],
        'household': guests.get_household(uid), 'householdBase': guests.get_base(uid),
        'choices': [{**c, **({'imageUrl': _offer_view(c['productId']).get('imageUrl')} if isinstance(c.get('productId'), str) else {})}
                    for c in _with_talk(store.active_choices(session_id, uid))],
    }


@app.get('/api/users/{user_id}/observed')
async def observed_of(user_id: str):
    if not store.get_persona(user_id):
        raise Fail(404, 'unknown user')
    return {'groups': observed(user_id)}


@app.get('/api/users/{user_id}/history')
async def history(user_id: str):
    persona = store.get_persona(user_id)
    if not persona:
        raise Fail(404, 'unknown user')
    rows = sorted(persona['history'], key=lambda h: h['purchasedAt'], reverse=True)
    out = []
    for h in rows:
        p = store.get_product(h['productId'])
        out.append({**h, 'name': p['name'], 'imageUrl': p.get('imageUrl')})
    return {'purchases': out}


@app.get('/api/users/{user_id}/products/{product_id}')
async def product_page(user_id: str, product_id: str, request: Request):
    session_id = request.query_params.get('sessionId')
    if not store.get_persona(user_id) or not valid_session(session_id):
        raise Fail(404, 'unknown user')
    detail = product_detail(session_id, user_id, product_id)
    if not detail:
        raise Fail(404, '구매한 적이 없는 상품이에요.')
    return detail


@app.get('/api/pictures')
async def pictures():
    return {'items': [{'name': p['name'], 'imageUrl': p['imageUrl'], 'productId': p['id'], 'price': (store.offer(p['id']) or {}).get('price')} for p in store.products if p.get('imageUrl')]}


@app.get('/api/products')
async def products(request: Request):
    q = request.query_params

    def text(k):
        return str(q.get(k, ''))[:60]
    try:
        lim = int(float(q.get('limit'))) or 60
    except Exception:
        lim = 60
    return browse(sessionId=q.get('sessionId') if valid_session(q.get('sessionId')) else '', userId=text('userId'), q=text('q').strip().lower(), group=text('group'),
                  sub=text('sub'), sort=text('sort') or 'mine', filter=text('filter'), brand=text('brand'), limit=lim)


@app.get('/api/market')
async def market(request: Request):
    return {'items': search_official(str(request.query_params.get('q', ''))[:50], 20)}


@app.get('/api/market/{product_id}')
async def market_one(product_id: str):
    prices = store_prices(product_id)
    if not prices:
        raise Fail(404, 'unknown product')
    return {**prices, 'history': price_history(product_id)}


# ---- request schemas ------------------------------------------------------------------------------
class Overrides(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    budget: Optional[int] = Field(None, ge=1000, le=2_000_000)
    budgetCut: Optional[int] = Field(None, ge=1, le=90)
    quantities: Optional[Dict[str, int]] = None
    skip: Optional[List[str]] = Field(None, max_length=20)
    cutBase: Optional[Literal['budget', 'cart', 'usual']] = None
    guests: Optional['Guests'] = None


class Guests(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    household: int = Field(ge=1, le=20)
    adults: int = Field(ge=0, le=20)
    children: int = Field(ge=0, le=20)


Overrides.model_rebuild()


class CartItem(BaseModel):
    model_config = ConfigDict(strict=True)
    productId: str = Field(max_length=60)
    quantity: int = Field(ge=1, le=10)


class Suggested(BaseModel):
    model_config = ConfigDict(strict=True)
    from_: str = Field(alias='from', max_length=60)
    to: str = Field(max_length=60)


class Context(BaseModel):
    model_config = ConfigDict(strict=True)
    focus: Optional[List[str]] = Field(None, max_length=12)
    offers: Optional[List[str]] = Field(None, max_length=40)
    word: Optional[str] = Field(None, max_length=20)
    asked: Optional[str] = Field(None, max_length=20)
    budget: Optional[int] = Field(None, gt=0, le=10_000_000)
    prefs: Optional[Dict[str, str]] = None
    suggested: Optional[Suggested] = None
    pendingBase: Optional[bool] = None
    pendingGuests: Optional[Dict[str, Any]] = None

    @field_validator('word', 'asked', mode='before')
    @classmethod
    def drop_long_word(cls, v):
        return None if isinstance(v, str) and len(v) > 20 else v


class Talk(BaseModel):
    model_config = ConfigDict(strict=True, extra='ignore')
    cart: Optional[List[CartItem]] = Field(None, max_length=60)
    context: Optional[Context] = None


def _overrides(raw):
    try:
        o = Overrides.model_validate(raw)
    except ValidationError:
        raise Fail(400, '선택 값이 올바르지 않아요.')
    for k, v in (o.quantities or {}).items():
        if not 1 <= v <= 10 or len(k) > 60:
            raise Fail(400, '선택 값이 올바르지 않아요.')
    return o.model_dump(exclude_none=True)


@app.post('/api/notes')
async def notes(request: Request):
    limit(request)
    body = await body_of(request)
    session_id, user_id, ids = body.get('sessionId'), body.get('userId'), body.get('productIds')
    if not valid_session(session_id) or not isinstance(user_id, str) or not store.get_persona(user_id) or not isinstance(ids, list):
        raise Fail(400, 'bad request')
    try:
        lines = await asyncio.wait_for(write_notes(userId=user_id, productIds=[i for i in ids if isinstance(i, str)], runtime=run_worker, signal=None), 15)
    except Exception:
        lines = []
    return {'lines': lines}


@app.post('/api/chat')
async def chat(request: Request):
    limit(request)
    body = await body_of(request)
    session_id, user_id, message = body.get('sessionId'), body.get('userId'), body.get('message')
    previous = body.get('previous')[:300] if isinstance(body.get('previous'), str) else ''
    overrides = _overrides(body.get('overrides') or {})
    try:
        talk = Talk.model_validate(body)
    except ValidationError:
        raise Fail(400, BAD)
    cart = [c.model_dump() for c in (talk.cart or [])]
    ctx = talk.context.model_dump(by_alias=True, exclude_none=True) if talk.context else {}
    if not valid_session(session_id) or not isinstance(user_id, str) or not store.get_persona(user_id) or not isinstance(message, str) or not message.strip() or len(message) > 300:
        raise Fail(400, BAD)
    text = message.strip()
    broken = interrupted_run(sessionId=session_id, userId=user_id, input=text, previous=previous, overrides=overrides)
    prev = (broken or {}).get('previous', previous) if broken else previous
    meta = {'sessionId': session_id, 'userId': user_id, 'kind': 'chat', 'input': text, 'previous': prev, 'overrides': overrides, 'resumedFrom': broken['id'] if broken else None}

    async def go(on_event, signal):
        if deep_chat.enabled():
            return await deep_chat.run_deep_request(sessionId=session_id, userId=user_id, message=text, previous=prev, overrides=overrides,
                                                    cart=cart, context=ctx, onEvent=on_event, signal=signal)
        return await run_request(sessionId=session_id, userId=user_id, message=text, previous=prev, overrides=overrides, cart=cart, context=ctx,
                                 resume=checkpoints_of(broken) if broken else None, runtime=run_worker, onEvent=on_event, signal=signal)
    return await stream(request, meta, go)


@app.post('/api/feedback')
async def feedback(request: Request):
    body = await body_of(request)
    session_id, user_id = body.get('sessionId'), body.get('userId')
    if not valid_session(session_id) or not isinstance(user_id, str) or not store.get_persona(user_id):
        raise Fail(400, 'bad request')
    saved = store.save_feedback(session_id, user_id, {k: body.get(k) for k in ('type', 'productId', 'brand', 'reason') if body.get(k) is not None})
    return JSONResponse({'saved': saved}, status_code=200 if saved else 400)


@app.post('/api/chip')
async def chip(request: Request):
    body = await body_of(request)
    session_id, user_id = body.get('sessionId'), body.get('userId')
    if not valid_session(session_id) or not isinstance(user_id, str) or not store.get_persona(user_id) or not isinstance(body.get('card'), dict):
        raise Fail(400, 'bad request')
    saved = chips.add(session_id, user_id, body.get('question'), body['card'])
    return JSONResponse({'saved': bool(saved)}, status_code=200 if saved else 400)


@app.post('/api/feedback/undo')
async def feedback_undo(request: Request):
    body = await body_of(request)
    session_id, user_id = body.get('sessionId'), body.get('userId')
    if not valid_session(session_id) or not isinstance(user_id, str) or not store.get_persona(user_id):
        raise Fail(400, 'bad request')
    removed = store.forget_feedback(session_id, user_id, {k: body.get(k) for k in ('type', 'productId', 'brand', 'reason') if body.get(k) is not None})
    return JSONResponse({'removed': removed}, status_code=200 if removed else 404)


def _in_talks(turns, user_id):
    session = {r['id']: r['sessionId'] for r in list_runs() if r['userId'] == user_id}
    session.update({t['id']: t['sessionId'] for t in turns if t.get('sessionId')})
    last, talks, talk_of = {}, 0, {}
    for t in sorted(turns, key=lambda t: t['at']):
        key = session.get(t['id'])
        before = last.get(key)
        if before and parse_ms(t['at']) - parse_ms(before['at']) < 30 * 60_000:
            talk = before['talk']
        else:
            talks += 1
            talk = talks
        last[key] = {'at': t['at'], 'talk': talk}
        talk_of[t['id']] = talk
    return [{**t, 'talk': talk_of.get(t['id'])} for t in turns]


def _proposed(done):
    out = []
    if not ((done or {}).get('result') or {}).get('replaceList'):
        return out  # only a prepared list is shown as a list; other answers show what they are about
    for i in ((done or {}).get('result') or {}).get('items') or []:
        if i.get('buyNow') is False or i.get('decision') == 'NO_ACTION':
            continue
        swapped = i.get('decision') == 'SUBSTITUTE' and i.get('alternative')
        chosen = i['alternative'] if swapped else i['original']
        product = store.get_product(chosen['productId'])
        if product:
            out.append({**chosen, 'currentPrice': product['price'], 'imageUrl': product.get('imageUrl'), 'quantity': i.get('quantity'), 'swapped': bool(swapped), 'replaces': i['original']['name'] if swapped else None, 'why': i.get('reason')})
    return out


@app.get('/api/users/{user_id}/conversations')
async def conversations(user_id: str, request: Request):
    session_id = request.query_params.get('sessionId')
    if not store.get_persona(user_id) or not valid_session(session_id):
        raise Fail(404, 'unknown user')
    turns = []
    for r in list_runs():
        if r['kind'] == 'price_event' or r.get('example') or r['sessionId'] not in (session_id, DEMO_SESSION) or r['userId'] != user_id:
            continue
        done = next((e for e in r['events'] if e.get('type') == 'done'), None)
        res = (done or {}).get('result') or {}
        turns.append({'id': r['id'], 'example': bool(r.get('example')), 'at': r['startedAt'], 'kind': r['kind'], 'question': r['input'], 'status': r['status'],
                      'seconds': None if r.get('latencyMs') is None else js_round(r['latencyMs'] / 100) / 10,
                      'found': [{'name': p['name'], 'price': p['price']} for p in res.get('found') or []], 'showing': res.get('showing') or [], 'answer': res.get('answer'),
                      'steps': run_steps(r['events']), 'items': _proposed(done)})
    for c in chips.of({session_id, DEMO_SESSION}, user_id):
        turns.append({'id': c['id'], 'example': False, 'at': c['at'], 'kind': 'chip', 'question': c['question'], 'status': 'done', 'seconds': None,
                      'found': [], 'showing': [], 'answer': None, 'steps': [], 'items': [], 'card': c['card'], 'sessionId': c['sessionId']})
    return {'turns': _in_talks(turns, user_id), 'choices': _with_talk(store.choice_history(session_id, user_id))}


@app.get('/api/nutrition')
async def nutrition(request: Request):
    limit(request)
    return await nutrition_of(str(request.query_params.get('q', ''))[:100])


# ---- outside events -------------------------------------------------------------------------------
inbox = open_inbox(inbox_file)
claims = f'{inbox_file}.claims'


async def handle_event(event):
    id_, session_id, user_id, product_id, new_price = event['id'], event['sessionId'], event['userId'], event['productId'], event['newPrice']
    key = f'{session_id}:{user_id}'
    hold = revocations.hold_of(key)
    if hold:
        err = RuntimeError(hold)
        err.held = True
        raise err
    mine = claim(claims, id_)
    if mine and mine.get('done'):
        return
    if not mine:
        raise RuntimeError('다른 서버가 처리하고 있어요.')
    try:
        async def work():
            record = start_run(sessionId=session_id, userId=user_id, kind='price_event', input=f'가격 변동 알림 {product_id} #{id_}')
            failure = {'error': None}

            def on_event(e):
                if e.get('type') == 'failed':
                    failure['error'] = e.get('error')
                record(slim_event(with_data_provenance(e)))
            await run_price_event(sessionId=session_id, userId=user_id, productId=product_id, newPrice=new_price, runtime=run_worker, onEvent=on_event, signal=Signal())
            if failure['error']:
                raise RuntimeError(failure['error'])
        await with_session_lock(key, work)
        mine['finish']()
    except BaseException:
        mine['release']()
        raise


queue = dispatcher(inbox, handle_event)


@app.post('/api/admin/events/inbox')
async def events_inbox(request: Request):
    admin(request)
    limit(request)
    body = await body_of(request)
    id_, session_id, user_id, product_id, new_price = (body.get(k) for k in ('id', 'sessionId', 'userId', 'productId', 'newPrice'))
    try:
        price_ok = float(new_price) > 0
    except Exception:
        price_ok = False
    if not re.fullmatch(r'[\w-]{1,80}', str(id_)) or not valid_session(session_id) or not isinstance(user_id, str) or not store.get_persona(user_id) \
            or not isinstance(product_id, str) or not store.get_product(product_id) or not price_ok:
        raise Fail(400, BAD)
    if queue.full():
        raise Fail(429, '대기 중인 사건이 너무 많아요. 잠시 후 다시 보내 주세요.')
    event = {'id': id_, 'sessionId': session_id, 'userId': user_id, 'productId': product_id, 'newPrice': float(new_price)}
    accepted = inbox.add(event)
    if accepted:
        asyncio.ensure_future(queue.run(event))
    return JSONResponse({'accepted': accepted}, status_code=202)


@app.post('/api/admin/tasks/control')
async def tasks_control(request: Request):
    admin(request)
    body = await body_of(request)
    session_id, user_id, st = body.get('sessionId'), body.get('userId'), body.get('state')
    if not valid_session(session_id) or not isinstance(user_id, str) or not store.get_persona(user_id) or st not in ('active', 'paused', 'cancelled'):
        raise Fail(400, BAD)
    key = f'{session_id}:{user_id}'
    revocations.assign(key, st)
    if st == 'active':
        if state_of(key) == 'held':
            move(key, 'parked')
        queue.resume()
    else:
        move(key, 'held')
    return {'state': st, 'agent': state_of(key)}


@app.post('/api/admin/tools/revoke')
async def tools_revoke(request: Request):
    admin(request)
    body = await body_of(request)
    tool = str(body.get('tool') or '')
    if not tool:
        raise Fail(400, '도구 이름이 필요해요.')
    if body.get('revoked') is False:
        revocations.revoked.discard(tool)
    else:
        revocations.revoked.add(tool)
    revocations.save()
    return {'revoked': list(revocations.revoked)}


@app.get('/api/runs')
async def runs_view(request: Request):
    """An administrator sees every run. A visitor sees the committed example runs and their own session's runs
    (step names only); what other sessions typed or received is never sent. A session id is not an identity:
    per-account access waits for real accounts."""
    admin_view = is_admin(request)
    sid = request.query_params.get('sessionId')
    out = []
    for r in list_runs():
        if not (admin_view or r.get('example') or (valid_session(sid) and r['sessionId'] == sid)):
            continue
        full = admin_view or bool(r.get('example') and can_view(request))
        rest = {k: v for k, v in r.items() if k not in ('sessionId', 'events') and (admin_view or k not in ('previous', 'overrides'))}
        out.append({**rest, 'full': full, 'events': r['events'] if full else [public_event(e) for e in r['events']]})
    return {'full': admin_view, 'runs': out}


@app.post('/api/admin/runs/{run_id}/resume')
async def runs_resume(run_id: str, request: Request):
    admin(request)
    limit(request)
    earlier = next((r for r in list_runs() if r['id'] == run_id and r['kind'] == 'chat'), None)
    if not earlier or not store.get_persona(earlier['userId']):
        raise Fail(404, '다시 이어갈 실행이 없어요.')
    if earlier['status'] == 'running':
        raise Fail(409, '아직 실행 중이라 이어서 실행할 수 없어요.')
    resume = checkpoints_of(earlier)
    session_id, user_id, message = earlier['sessionId'], earlier['userId'], earlier['input']
    previous, overrides = earlier.get('previous') or '', earlier.get('overrides') or {}
    meta = {'sessionId': session_id, 'userId': user_id, 'kind': 'chat', 'input': message, 'previous': previous, 'overrides': overrides, 'resumedFrom': earlier['id']}

    async def go(on_event, signal):
        return await run_request(sessionId=session_id, userId=user_id, message=message, previous=previous, overrides=overrides, resume=resume, runtime=run_worker, onEvent=on_event, signal=signal)
    return await stream(request, meta, go)


@app.post('/api/admin/events/price')
async def events_price(request: Request):
    admin(request)
    limit(request)
    body = await body_of(request)
    session_id, user_id = body.get('sessionId'), body.get('userId')
    if not valid_session(session_id) or not isinstance(user_id, str) or not store.get_persona(user_id):
        raise Fail(400, BAD)
    fb = store.get_feedback(session_id, user_id)
    cands = [p for p in store.patterns(user_id) if p['productId'] not in fb['skipOnce'] and store.is_allowed(store.get_product(p['productId']), fb)]
    cands.sort(key=lambda p: (-int(p['due']), -p['purchaseCount']))
    if not cands:
        raise Fail(409, '시뮬레이션할 상품이 없어요.')
    target = cands[0]
    new_price = js_round(max(target['currentPrice'], target['lastPaidPerPackage'] or 0) * 1.2 / 10) * 10
    meta = {'sessionId': session_id, 'userId': user_id, 'kind': 'price_event', 'input': f"{target['name']} 가격 변동 시뮬레이션"}

    async def go(on_event, signal):
        return await run_price_event(sessionId=session_id, userId=user_id, productId=target['productId'], newPrice=new_price, runtime=run_worker, onEvent=on_event, signal=signal)
    return await stream(request, meta, go)


@app.get('/api/admin/market-cases')
async def market_cases(request: Request):
    view(request)
    return {'cases': case_table()}


@app.post('/api/admin/market-cases/{case_id}')
async def market_case(case_id: str, request: Request):
    admin(request)
    limit(request)
    target = case_target(case_id)
    if not target:
        raise Fail(404, '이 상황에 맞는 기록이 있는 계정이 없어요.')
    user_id, signals, situation = target['userId'], target['signals'], target['situation']
    session_id = f'market-case-{case_id}'
    message = '이번 주 장보기 준비해 줘'
    meta = {'sessionId': session_id, 'userId': user_id, 'kind': 'chat', 'input': f'[가상 상황: {situation}] {message}'}

    async def go(on_event, signal):
        return await run_request(sessionId=session_id, userId=user_id, message=message, signals=signals, runtime=run_worker, onEvent=on_event, signal=signal)
    return await stream(request, meta, go)


def _eval_report():
    f = ROOT / 'data' / 'eval' / 'report.json'
    return json.loads(f.read_text('utf8')) if f.exists() else None


def _registry_counts():
    d = data_report()
    rep = _eval_report()
    return {'survey': d['priceObservations']['officialSurvey'], 'monthly': d['priceObservations']['officialMonthly'], 'evaluation': rep['transactions'] if rep else None, 'research': 1, 'articles': 5}


@app.get('/api/admin/stats')
async def stats(request: Request):
    view(request)
    counts = {'products': len(store.products), 'purchases': sum(len(p['history']) for p in store.personas), 'users': len(store.personas)}
    extra = {**counts, **_registry_counts()}
    return {
        'counts': counts, 'provider': PROVIDER,
        'models': {w.label: model_for_worker(PROVIDER, w.id)['model'] for w in (workers.router, workers.purchase, workers.product)},
        'observedAt': sorted(p['observedAt'] for p in store.products if p.get('observedAt'))[-1],
        'sources': [{**s, 'count': (extra.get(s['countKey']) if s.get('countKey') else None)} for s in registry],
    }


@app.get('/api/admin/eval')
async def admin_eval(request: Request):
    view(request)
    rep = _eval_report()
    return {**rep, 'scenarios': latest_scenarios()} if rep else None


@app.get('/api/admin/data')
async def admin_data(request: Request):
    view(request)
    return data_report()


@app.get('/api/admin/users')
async def admin_users(request: Request):
    view(request)
    return [{**{k: v for k, v in p.items() if k != 'history'}, 'purchaseCount': len(p['history']), 'code': evidence['personas'][p['id']]['code'], 'pattern': evidence['personas'][p['id']]['pattern']} for p in store.personas]


@app.get('/api/admin/users/{user_id}')
async def admin_user(user_id: str, request: Request):
    view(request)
    persona = store.get_persona(user_id)
    if not persona:
        raise Fail(404, 'unknown user')
    sid = str(request.query_params.get('sessionId', ''))
    profile = {k: v for k, v in persona.items() if k != 'history'}
    return {
        'profile': profile,
        'evidence': {'type': evidence['type'], 'verification': evidence['verification'], 'research': evidence['research'], **evidence['personas'][persona['id']]},
        'patterns': store.patterns(persona['id']),
        'memory': memory_of(sid, persona['id'], list_runs()),
        'analytics': analytics_of(sid, persona['id']),
        'preferences': store.get_feedback(sid, persona['id']),
        'history': [{**h, 'name': store.get_product(h['productId'])['name']} for h in persona['history']],
    }


# ---- screens --------------------------------------------------------------------------------------
dist = ROOT / 'frontend' / 'dist'
if dist.exists():
    @app.get('/admin')
    @app.get('/shop')
    @app.get('/agent')
    async def spa():
        return FileResponse(dist / 'index.html')
    app.mount('/', StaticFiles(directory=dist, html=True), name='static')


@app.on_event('startup')
async def _startup():
    if os.environ.get('AUTO_RESUME') == '1':
        queue.resume()
        for earlier in to_resume(list_runs()):
            sid, uid, message = earlier['sessionId'], earlier['userId'], earlier['input']
            previous, overrides = earlier.get('previous') or '', earlier.get('overrides') or {}

            async def one(earlier=earlier, sid=sid, uid=uid, message=message, previous=previous, overrides=overrides):
                async def work():
                    record = start_run(sessionId=sid, userId=uid, kind='chat', input=message, previous=previous, overrides=overrides, resumedFrom=earlier['id'])
                    return await run_request(sessionId=sid, userId=uid, message=message, previous=previous, overrides=overrides, resume=checkpoints_of(earlier),
                                             runtime=run_worker, onEvent=lambda e: record(slim_event(with_data_provenance(e))), signal=Signal())
                try:
                    await with_session_lock(f'{sid}:{uid}', work)
                except Exception as error:
                    print('auto resume failed:', error)
            asyncio.ensure_future(one())


@app.on_event('shutdown')
async def _shutdown():
    state['stopping'] = True
