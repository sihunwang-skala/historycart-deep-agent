"""Event schema, fingerprinting and the deterministic gate that runs before any model call."""
import hashlib
import json
import os
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .. import store
from ..analytics import PRICE_RISE_THRESHOLD
from . import memory

EventType = Literal['price_increase', 'price_decrease', 'purchase_cycle_due', 'seasonal_opportunity', 'availability_change',
                    'preference_update', 'budget_change', 'recommendation_resolved']
PRICE_TYPES = ('price_increase', 'price_decrease')


class Event(BaseModel):
    model_config = ConfigDict(extra='forbid')
    event_id: str = Field(pattern=r'^[\w.:-]{1,80}$')
    event_type: EventType
    user_id: str
    product_id: Optional[str] = None
    occurred_at: str
    previous_value: Any = None
    current_value: Any = None
    source: str = Field('local', max_length=40)
    event_version: int = 1


def _number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def check(event):
    """What the schema cannot say: ids exist and each type carries the values it needs. Returns an error or None."""
    if not store.get_persona(event.user_id):
        return 'unknown user'
    if event.event_type in (*PRICE_TYPES, 'purchase_cycle_due', 'seasonal_opportunity', 'availability_change', 'recommendation_resolved'):
        if not store.get_product(event.product_id):
            return 'unknown product'
    if event.event_type in PRICE_TYPES and not (_number(event.previous_value) and _number(event.current_value)):
        return 'price events need previous_value and current_value'
    if event.event_type == 'budget_change' and not _number(event.current_value):
        return 'budget_change needs a positive current_value'
    if event.event_type == 'preference_update' and not (isinstance(event.current_value, dict) and event.current_value.get('type')):
        return 'preference_update needs current_value.type'
    return None


def state_key(event):
    """One changing fact. A rise and a fall of the same product are the same fact (its price)."""
    family = 'price' if event.event_type in PRICE_TYPES else event.event_type
    detail = event.current_value.get('type') if isinstance(event.current_value, dict) else ''
    return f'{event.user_id}|{family}|{event.product_id or ""}|{detail}'


def fingerprint(event):
    body = [event.user_id, event.event_type, event.product_id, event.previous_value, event.current_value, event.event_version]
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def duplicate_of(session_id, event):
    """The execution that already handled this event id, or this same state of this fact."""
    seen = memory.read('events.json', {'ids': {}, 'states': {}})
    by_id = seen['ids'].get(f'{session_id}|{event.event_id}')
    if by_id:
        return by_id, 'same event_id'
    last = seen['states'].get(f'{session_id}|{state_key(event)}')
    if last and last['fingerprint'] == fingerprint(event):
        return last['execution'], 'same state as the last handled event'
    return None, None


def mark(session_id, event, execution_id):
    def change(seen):
        seen['ids'][f'{session_id}|{event.event_id}'] = execution_id
        seen['states'][f'{session_id}|{state_key(event)}'] = {'fingerprint': fingerprint(event), 'execution': execution_id}
    memory.update('events.json', {'ids': {}, 'states': {}}, change)


def unmark(session_id, event):
    """A failed run may be tried again."""
    def change(seen):
        seen['ids'].pop(f'{session_id}|{event.event_id}', None)
        seen['states'].pop(f'{session_id}|{state_key(event)}', None)
    memory.update('events.json', {'ids': {}, 'states': {}}, change)


def min_change(pattern=None, essential=False):
    """Products bought every week or marked as essential are watched twice as closely."""
    change = float(os.environ.get('EVENT_PRICE_CHANGE', PRICE_RISE_THRESHOLD))
    interval = pattern and pattern['expectedIntervalDays']
    return change / 2 if essential or (interval and interval <= 7) else change


def relevance(session_id, event):
    """(outcome, reason) when code can decide alone that nothing should be done; otherwise None."""
    fb = store.get_feedback(session_id, event.user_id)
    product = store.get_product(event.product_id)
    if event.event_type == 'recommendation_resolved':
        return 'NO_ACTION', '이미 해결된 추천이라 대기 중인 제안을 닫았어요.'
    if event.event_type in ('budget_change', 'preference_update'):
        return None
    if not store.is_allowed(product, fb) and event.event_type != 'availability_change':
        return 'NO_ACTION', '빼기로 하신 상품이나 브랜드예요.'
    if event.product_id in fb['skipOnce']:
        return 'NO_ACTION', '이번에는 필요 없다고 하신 상품이에요.'
    pattern = next((p for p in store.patterns(event.user_id) if p['productId'] == event.product_id), None)
    if not pattern:
        return 'NO_ACTION', '사신 적이 없는 상품이에요.'
    if event.event_type in PRICE_TYPES:
        rate = (event.current_value - event.previous_value) / event.previous_value
        rose = event.event_type == 'price_increase'
        threshold = min_change(pattern, event.product_id in fb['essentials'])
        if (rate < threshold - 1e-9) if rose else (rate > -threshold + 1e-9):
            return 'NO_ACTION', f'가격 변화 {rate:+.0%}는 알려 드릴 기준({threshold:.0%})보다 작아요.'
    if event.event_type in (*PRICE_TYPES, 'purchase_cycle_due', 'availability_change'):
        expected = pattern['expectedIntervalDays']
        if expected and pattern['daysSinceLast'] < expected * 0.5:
            return 'WAIT', f"{pattern['daysSinceLast']}일 전에 사셨어요. 보통 {expected}일마다 사셔서 아직 필요 없어요."
        if pattern['lapsed']:
            return 'NO_ACTION', '한동안 사지 않으신 상품이에요.'
    if event.event_type == 'seasonal_opportunity' and not pattern['seasonal']:
        return 'NO_ACTION', '이 상품은 제철에 몰아 사신 기록이 없어요.'
    if event.event_type == 'availability_change' and event.current_value is not False:
        return 'NO_ACTION', '다시 살 수 있게 된 것은 따로 알리지 않아요.'
    return None
