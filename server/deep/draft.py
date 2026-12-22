"""Deterministic validation of what the agent proposes. Every id, number and rule is re-checked here."""
import re

from .. import store
from ..optimize import optimize_list
from ..orchestrator.validate import validate_decisions
from . import memory


def allowed_substitutes(session_id, user_id, product_id, sold_out=()):
    out = memory.rejected_for(user_id, product_id) | set(sold_out)
    return [s for s in store.substitutes(session_id, user_id, product_id) if s['productId'] not in out]


def _new_item(product, quantity, reason):
    """A product the customer has never bought: no pattern to compare with."""
    return {'decision': 'KEEP', 'reason': reason, 'buyNow': True, 'requested': True, 'holdReason': None, 'purchaseReason': reason,
            'quantity': quantity, 'original': {**store.offer(product['id']), 'imageUrl': product.get('imageUrl')}, 'alternative': None,
            'previousPrice': None, 'priceChangeRate': None, 'lineTotal': product['price'] * quantity, 'saving': None}


def build(session_id, user_id, lines, requested=False, budget=None, sold_out=()):
    saved = store.get_feedback(session_id, user_id)
    profile = memory.profile(user_id)
    budget = budget or profile['budget']
    bought = {p['productId']: p for p in store.patterns(user_id)}
    issues, candidates, decisions, extra, seen = [], [], [], [], set()
    for line in lines:
        product = store.get_product(line.get('originalId'))
        if not product:
            issues.append(f"없는 상품 번호 제외: {line.get('originalId')}")
            continue
        if product['id'] in seen:
            continue
        seen.add(product['id'])
        if not store.is_allowed(product, saved) or product['id'] in saved['skipOnce']:
            issues.append(f"{product['name']}: 빼기로 한 상품이라 제외")
            continue
        quantity = max(1, min(10, int(line.get('quantity') or 1)))
        if product['id'] not in bought:
            if requested:
                extra.append(_new_item(product, quantity, line.get('reason') or '요청하신 상품'))
            else:
                issues.append(f"{product['name']}: 구매 이력이 없어 제외")
            continue
        recommended = line.get('recommendedId') or product['id']
        decision = line.get('decision') or 'KEEP'
        if product['id'] in sold_out and recommended in (product['id'], *sold_out):
            others = allowed_substitutes(session_id, user_id, product['id'], sold_out)
            if others:
                recommended, decision = others[0]['productId'], 'SUBSTITUTE'
        if recommended in memory.rejected_for(user_id, product['id']):
            issues.append(f"{product['name']}: 거절하신 대체 상품 제외")
            recommended = product['id']
        candidates.append({'productId': product['id'], 'quantity': quantity, 'reason': line.get('reason') or '', 'requested': requested})
        decisions.append({'originalId': product['id'], 'recommendedId': recommended, 'decision': decision, 'reason': line.get('reason') or ''})
    checked = validate_decisions(candidates, decisions, session_id, user_id)
    items = [*checked['items'], *extra]
    for item in items:
        chosen = item['alternative'] if item['decision'] == 'SUBSTITUTE' else item['original']
        if chosen['productId'] in sold_out:
            item.update(buyNow=False, lineTotal=0, saving=None, holdReason='품절이라 담지 않았어요')
    note = None
    if budget:
        essentials = set(saved['essentials'])
        fitted = optimize_list(items, budget, essentials, urgency=lambda i: 0)
        items, note = fitted['items'], fitted['note']
    for item in items:
        # The model writes its reason before code fits the list; a product that is in the list must not say it was left out.
        if item['buyNow'] and re.search(r'제외|보류|뺐|빼고|담지 않', item.get('reason') or ''):
            item['reason'] = item.get('purchaseReason') or '구매 시기가 된 상품'
    total = sum(i['lineTotal'] for i in items)
    return {'items': items, 'issues': [*issues, *checked['issues']], 'budget': budget, 'budgetNote': note, 'total': total,
            'saving': sum(i.get('saving') or 0 for i in items), 'overBudget': bool(budget and total > budget)}


def needs_approval(draft):
    """Something would change: a purchase now, or a switch to another product."""
    return bool(draft) and any(i['buyNow'] or i['decision'] == 'SUBSTITUTE' for i in draft['items'])


def brief(item):
    alt = item.get('alternative')
    return {'productId': item['original']['productId'], 'name': item['original']['name'], 'price': item['original']['price'],
            'quantity': item['quantity'], 'decision': item['decision'], 'buyNow': item['buyNow'], 'reason': item['reason'],
            'alternativeId': alt and alt['productId'], 'alternativeName': alt and alt['name'], 'alternativePrice': alt and alt['price'],
            'lineTotal': item['lineTotal'], 'saving': item.get('saving'), 'holdReason': item.get('holdReason')}
