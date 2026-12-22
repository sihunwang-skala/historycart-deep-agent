"""The ledger: what was last seen. Only a change against it becomes an event, so no new information means silence.

The first look is the baseline and says nothing. A change below the threshold keeps the old baseline, so small
rises that add up are still noticed."""
from .. import store
from ..jsutil import now_iso
from . import events, memory


def observations_of(user_id):
    """The current price and availability of everything this customer has bought."""
    return [{'productId': p['productId'], 'price': p['currentPrice'], 'available': store.get_product(p['productId']).get('available') is not False}
            for p in store.patterns(user_id)]


def look(session_id, user_id, observations=None, today=None):
    """Compare with the ledger and return (events for what changed, how much was looked at, whether this was the baseline)."""
    today = today or store.TODAY
    seen_now = {o['productId']: o for o in observations_of(user_id)}
    for o in observations or []:
        if o.get('productId') in seen_now:
            seen_now[o['productId']] = {**seen_now[o['productId']], **{k: o[k] for k in ('price', 'available') if k in o}}
    patterns = {p['productId']: p for p in store.patterns(user_id)}
    essentials = store.get_feedback(session_id, user_id)['essentials']
    out = []

    def event(type_, product_id, previous=None, current=None):
        out.append({'event_id': f'watch-{type_}-{product_id}-{current if current is not None else patterns[product_id]["nextExpectedAt"]}'[:80],
                    'event_type': type_, 'user_id': user_id, 'product_id': product_id, 'occurred_at': now_iso(),
                    'previous_value': previous, 'current_value': current, 'source': 'watch', 'event_version': 1})

    def change(ledger):
        key = f'{session_id}|{user_id}'
        first = key not in ledger
        mine = ledger.get(key, {})
        for product_id, now in seen_now.items():
            pattern = patterns[product_id]
            due = pattern['nextExpectedAt'] if pattern['due'] else None
            before = mine.get(product_id)
            if first or before is None:
                mine[product_id] = {'price': now['price'], 'available': now['available'], 'due': due}
                continue
            rate = (now['price'] - before['price']) / before['price'] if before['price'] else 0
            if abs(rate) >= events.min_change(pattern, product_id in essentials) - 1e-9:
                event('price_increase' if rate > 0 else 'price_decrease', product_id, before['price'], now['price'])
                before['previous'], before['price'] = before['price'], now['price']
            if before['available'] and not now['available']:
                event('availability_change', product_id, True, False)
            before['available'] = now['available']
            if due and due != before['due']:
                event('purchase_cycle_due', product_id)
            before['due'] = due
        ledger[key] = mine
        return first
    baseline = memory.update('ledger.json', {}, change)
    return out, len(seen_now), baseline


def forget(session_id, user_id):
    memory.update('ledger.json', {}, lambda ledger: ledger.pop(f'{session_id}|{user_id}', None))


def shelf(session_id, user_id):
    """The watched products as the screen shows them: what was seen, how it moved, and when it is next needed."""
    seen = memory.read('ledger.json', {}).get(f'{session_id}|{user_id}', {})
    moved = {}
    for r in memory.read('executions.json', []):
        e = r['event']
        if r['sessionId'] == session_id and e['user_id'] == user_id and e['event_type'] in events.PRICE_TYPES:
            moved[e['product_id']] = (e['previous_value'], e['current_value'])
    essentials = set(store.get_feedback(session_id, user_id)['essentials'])
    rows = []
    for p in store.patterns(user_id):
        product = store.get_product(p['productId'])
        mine = seen.get(p['productId'], {})
        previous, price = moved.get(p['productId']) or (mine.get('previous'), mine.get('price', p['currentPrice']))
        interval, since = p['expectedIntervalDays'], p['daysSinceLast']
        rows.append({'productId': p['productId'], 'name': product['name'], 'imageUrl': product.get('imageUrl'), 'price': price,
                     'previous': previous if previous != price else None, 'interval': interval, 'daysSince': since,
                     'daysLeft': None if interval is None else round(interval - since), 'due': p['due'], 'lapsed': p['lapsed'],
                     'essential': p['productId'] in essentials, 'seasonal': p['seasonal'],
                     'available': mine.get('available', True), 'watching': bool(mine)})
    return sorted(rows, key=lambda r: (r['previous'] is None, not r['essential'], not r['seasonal'], r['lapsed'], not r['due'], r['daysLeft'] if r['daysLeft'] is not None else 999))
