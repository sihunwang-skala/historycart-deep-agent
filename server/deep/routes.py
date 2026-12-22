"""HTTP routes of the event-driven agent. The same session and rate limits as the rest of the server apply."""
import asyncio
from datetime import datetime

from fastapi import Request

from .. import store
from ..jsutil import now_iso
from ..session_lock import with_session_lock
from . import actions, briefing, pipeline, scenarios, watch
from .model import has_key, model_name, provider


def _named(record):
    """A record that never reached the model has only the product number; the screen shows its name."""
    event = record.get('event') or {}
    product = store.get_product(event.get('product_id'))
    return {**record, 'event': {**event, 'productName': event.get('productName') or product and product['name']}}


def register(app, limit, body_of, valid_session, Fail):
    def who(session_id, user_id):
        if not valid_session(session_id) or not isinstance(user_id, str) or not store.get_persona(user_id):
            raise Fail(400, '요청 형식이 올바르지 않아요.')

    def status():
        return {'provider': provider(), 'model': model_name(), 'ready': has_key(), 'tracing': pipeline.tracing_on()}

    async def locked(session_id, user_id, work):
        return await with_session_lock(f'agent:{session_id}:{user_id}', work)

    @app.get('/api/agent/state')
    async def state(sessionId: str = '', userId: str = ''):
        who(sessionId, userId)
        now = datetime.now()
        if briefing.due(sessionId, userId, now):
            async def scheduled():
                return briefing.build(sessionId, userId, now)
            await locked(sessionId, userId, scheduled)
        return {'status': status(), 'scenarios': scenarios.listing(userId), 'executions': [_named(r) for r in pipeline.records(sessionId, userId)],
                'shelf': watch.shelf(sessionId, userId), 'name': store.get_persona(userId).get('name')}

    @app.post('/api/agent/events')
    async def event(request: Request):
        limit(request)
        body = await body_of(request)
        session_id, payload = body.get('sessionId'), body.get('event')
        if not isinstance(payload, dict):
            raise Fail(400, '사건 내용이 필요해요.')
        who(session_id, payload.get('user_id'))
        if not has_key():
            raise Fail(503, '모델 키가 설정되어 있지 않아요.')
        try:
            # Events from the web are always dry runs unless the sender asks to apply the approved result.
            return await locked(session_id, payload['user_id'],
                                lambda: pipeline.handle(session_id, payload, dry_run=body.get('dryRun') is not False))
        except ValueError as error:
            raise Fail(400, f'사건을 읽지 못했어요: {str(error)[:200]}')

    @app.post('/api/agent/replay')
    async def replay(request: Request):
        limit(request)
        body = await body_of(request)
        session_id, user_id = body.get('sessionId'), body.get('userId')
        who(session_id, user_id)
        events_ = scenarios.events_for(user_id, body.get('scenario'))
        if not events_:
            raise Fail(404, '해당하는 시나리오가 없어요.')
        if not has_key():
            raise Fail(503, '모델 키가 설정되어 있지 않아요.')

        async def work():
            return [await pipeline.handle(session_id, e, dry_run=True) for e in events_]
        return {'executions': await locked(session_id, user_id, work)}

    @app.post('/api/agent/briefing')
    async def brief_now(request: Request):
        limit(request)
        body = await body_of(request)
        session_id, user_id = body.get('sessionId'), body.get('userId')
        who(session_id, user_id)

        async def work():
            waiting = len(briefing.waiting(session_id, user_id))
            return {'waiting': waiting, 'briefing': briefing.build(session_id, user_id, datetime.now())}
        return await locked(session_id, user_id, work)

    @app.post('/api/agent/watch')
    async def look(request: Request):
        """Compare what is seen now with the ledger. Nothing changed means no model call and no message."""
        limit(request)
        body = await body_of(request)
        session_id, user_id, observations = body.get('sessionId'), body.get('userId'), body.get('observations')
        who(session_id, user_id)
        if observations is not None and not (isinstance(observations, list) and len(observations) <= 50 and all(
                isinstance(o, dict) and store.get_product(o.get('productId'))
                and ('price' not in o or isinstance(o['price'], (int, float)) and o['price'] > 0) for o in observations)):
            raise Fail(400, '관찰 값 형식이 올바르지 않아요.')
        if observations is None and body.get('simulate') == 'price_rise':
            rise = scenarios.events_for(user_id, 'price_rise')
            observations = [{'productId': rise[0]['product_id'], 'price': rise[0]['current_value']}] if rise else []

        async def work():
            found, looked, baseline = watch.look(session_id, user_id, observations)
            if found and not has_key():
                raise Fail(503, '모델 키가 설정되어 있지 않아요.')
            done = [await pipeline.handle(session_id, e, dry_run=True) for e in found[:5]]
            return {'looked': looked, 'changes': len(found), 'baseline': baseline, 'silent': not found, 'executions': done}
        return await locked(session_id, user_id, work)

    @app.post('/api/agent/reset')
    async def reset(request: Request):
        body = await body_of(request)
        session_id, user_id = body.get('sessionId'), body.get('userId')
        who(session_id, user_id)
        pipeline.reset(session_id, user_id)
        return {'reset': True, 'at': now_iso()}

    @app.post('/api/agent/actions/{action_id}/{decision}')
    async def decide(action_id: str, decision: str, request: Request):
        limit(request)
        body = await body_of(request)
        session_id, user_id = body.get('sessionId'), body.get('userId')
        who(session_id, user_id)
        quantities = body.get('quantities')
        if quantities is not None and not (isinstance(quantities, dict) and all(isinstance(v, int) and 0 <= v <= 10 for v in quantities.values())):
            raise Fail(400, '수량은 0에서 10 사이여야 해요.')
        try:
            return {'action': await locked(session_id, user_id, lambda: pipeline.decide(action_id, session_id, user_id, decision, body.get('hash'), quantities))}
        except actions.ActionError as error:
            raise Fail(error.status, str(error))
