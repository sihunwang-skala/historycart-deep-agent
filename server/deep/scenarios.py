"""Deterministic demo events, built from the demo customer's own history so they replay the same way."""
from .. import store

AT = '2026-12-10T09:00:00+09:00'


def _products(user_id):
    rows = [p for p in store.patterns(user_id) if p['purchaseCount'] >= 3 and not p['lapsed'] and p['expectedIntervalDays']]
    due = sorted((p for p in rows if p['daysSinceLast'] >= p['expectedIntervalDays'] * 0.5), key=lambda p: -p['purchaseCount'])
    fresh = sorted((p for p in rows if p['daysSinceLast'] < p['expectedIntervalDays'] * 0.5), key=lambda p: -p['purchaseCount'])
    with_substitute = [p for p in due if store.substitutes('scenario-probe', user_id, p['productId'])]
    return (with_substitute or due), fresh


def _event(user_id, name, type_, product=None, previous=None, current=None):
    return {'event_id': f'{user_id}-{name}', 'event_type': type_, 'user_id': user_id, 'product_id': product, 'occurred_at': AT,
            'previous_value': previous, 'current_value': current, 'source': 'replay', 'event_version': 1}


def _rise(user_id, name, pattern, rate=1.25):
    price = store.get_product(pattern['productId'])['price']
    return _event(user_id, name, 'price_increase', pattern['productId'], price, round(price * rate / 10) * 10)


def build(user_id):
    """name -> (title, events)"""
    due, fresh = _products(user_id)
    out = {}
    if due:
        rise = _rise(user_id, 'price-rise', due[0])
        out['price_rise'] = ('자주 사는 상품 값이 25% 오름', [rise])
        out['duplicate'] = ('같은 사건이 다시 도착', [rise, {**rise, 'event_id': f'{user_id}-price-rise-again'}])
        out['small_change'] = ('값이 3%만 오름', [_rise(user_id, 'small-rise', due[0], 1.03)])
    if fresh:
        out['already_bought'] = ('방금 산 상품 값이 오름', [_rise(user_id, 'recent-rise', fresh[0])])
    budget = store.get_persona(user_id).get('budget') or 60000
    out['budget_change'] = ('장보기 예산을 줄임', [_event(user_id, 'budget', 'budget_change', previous=budget, current=round(budget * 0.5 / 1000) * 1000)])
    if due:
        brand = store.get_product(due[0]['productId']).get('brand')
        out['brand_exclusion'] = (f'{brand} 브랜드를 빼기로 함', [_event(user_id, 'brand', 'preference_update', current={'type': 'exclude_brand', 'brand': brand})])
    out['cycle_due'] = ('살 때가 된 상품', [_event(user_id, 'cycle', 'purchase_cycle_due', due[0]['productId'])]) if due else None
    return {k: v for k, v in out.items() if v}


def events_for(user_id, name):
    found = build(user_id).get(name)
    return found[1] if found else None


def listing(user_id):
    return [{'id': k, 'title': v[0], 'events': len(v[1])} for k, v in build(user_id).items()]
