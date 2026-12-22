"""LangChain tools over the existing business functions. No business rule is written twice."""
from typing import List, Literal, Optional

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from .. import store
from ..catalog import browse
from ..market import best_reference, price_history
from ..price_history import detect_change  # noqa: F401
from . import draft as drafts
from . import memory


class Line(BaseModel):
    originalId: str = Field(description='product id the customer usually buys (or asked for)')
    recommendedId: Optional[str] = Field(None, description='substitute id from find_substitutes; omit to keep the original')
    decision: Literal['KEEP', 'SUBSTITUTE', 'CONFIRM', 'NO_ACTION'] = 'KEEP'
    quantity: int = Field(1, ge=1, le=10)
    reason: str = Field(description='one short Korean phrase')


class Amount(BaseModel):
    productId: str
    quantity: int = Field(1, ge=1, le=10)


PATTERN_KEYS = ('productId', 'name', 'brand', 'purchaseCount', 'medianIntervalDays', 'daysSinceLast', 'lastPurchasedAt', 'typicalQuantity',
                'lastPaidPerPackage', 'currentPrice', 'priceChangeRate', 'priceRose', 'due', 'soon', 'lapsed', 'seasonal', 'trend', 'confidence', 'nextExpectedAt')


def _need(product_id):
    product = store.get_product(product_id)
    if not product:
        raise ValueError(f'unknown product id: {product_id}. Search for it first.')
    return product


def make_tools(ctx):
    """Tools bound to one user and session. The model has no parameter that could name another user."""
    sid, uid = ctx.session_id, ctx.user_id

    def seen(source, data):
        ctx.evidence.append({'source': source, 'data': data})
        return data

    @tool
    def get_purchase_history(product_id: Optional[str] = None, limit: int = 10) -> list:
        """Past purchases of this customer, newest first. Give product_id for one product."""
        rows = [h for h in store.get_persona(uid)['history'] if not product_id or h['productId'] == product_id]
        rows = sorted(rows, key=lambda h: h['purchasedAt'], reverse=True)[:max(1, min(30, limit))]
        return seen('purchase_history', [{'productId': h['productId'], 'name': _need(h['productId'])['name'], 'date': h['purchasedAt'],
                                          'quantity': h['quantity'], 'paidWon': h.get('totalPrice')} for h in rows])

    @tool
    def get_purchase_frequency(product_ids: Optional[List[str]] = None) -> list:
        """How often each product is bought, days since the last purchase and whether it is due now. Without ids: what is due or soon."""
        rows = store.patterns(uid)
        rows = [p for p in rows if p['productId'] in product_ids] if product_ids else [p for p in rows if p['due'] or p['soon']]
        return seen('purchase_frequency', [{k: p[k] for k in PATTERN_KEYS} for p in rows[:15]])

    @tool
    def get_user_preferences() -> dict:
        """Budget, household size, preferred and excluded brands and products, temporary exclusions, rejected substitutes."""
        fb, profile = store.get_feedback(sid, uid), memory.profile(uid)
        persona = store.get_persona(uid)
        return seen('preferences', {
            'budgetWon': profile['budget'] or persona.get('budget'), 'householdSize': profile['household'],
            'preferredBrands': fb['preferredBrands'], 'permanentlyExcludedBrands': fb['excludedBrands'],
            'permanentlyExcludedProducts': fb['excludedProducts'], 'skippedThisTime': fb['skipOnce'], 'essentials': fb['essentials'],
            'priceFirst': fb['priceFirst'], 'priceSensitive': fb['priceSensitive'], 'preferLarge': fb['preferLarge'],
            'rejectedSubstitutes': profile['rejectedSubstitutes']})

    @tool
    def get_product_details(product_id: str) -> dict:
        """Name, brand, price, package size and unit price of one product."""
        _need(product_id)
        return seen('product', store.offer(product_id))

    @tool
    def search_products(query: str) -> list:
        """Search the product catalogue by Korean product-name words."""
        found = browse(sid, uid, query[:40], limit=8)
        rows = found.get('items') or found.get('products') or []
        ids = [r.get('productId') or r.get('id') for r in rows]
        return seen('search', [store.offer(i) for i in ids if store.get_product(i)])

    @tool
    def get_current_price(product_id: str) -> dict:
        """Current selling price (a simulated event price is marked simulated=true)."""
        product = _need(product_id)
        return seen('current_price', {'productId': product_id, 'name': product['name'], 'priceWon': product['price'], 'simulated': bool(product.get('simulated'))})

    @tool
    def get_price_history(product_id: str) -> dict:
        """What this customer paid before, and the public store price survey for a comparable product if there is one."""
        product = _need(product_id)
        paid = [{'date': h['purchasedAt'], 'wonPerPackage': round(h['totalPrice'] / h['quantity'])}
                for h in store.get_persona(uid)['history'] if h['productId'] == product_id and h.get('totalPrice')]
        ref = best_reference(product['name'])
        survey = price_history(ref['id']) if ref and ref.get('id') else None
        return seen('price_history', {'productId': product_id, 'paidByCustomer': paid[-6:],
                                      'storeSurvey': survey and {'name': survey['name'], 'yearly': survey['yearly'], 'note': survey['note']}})

    @tool
    def compare_unit_prices(product_ids: List[str]) -> list:
        """Unit price (won per g or ml) of several products, cheapest first."""
        rows = [store.offer(_need(i)['id']) for i in product_ids[:8]]
        return seen('unit_prices', sorted(rows, key=lambda r: (r['unitPrice'] is None, r['unitPrice'] or 0)))

    @tool
    def find_substitutes(product_id: str) -> list:
        """Cheaper-per-unit products of the same kind that respect this customer's exclusions and past rejections."""
        _need(product_id)
        rows = drafts.allowed_substitutes(sid, uid, product_id, ctx.sold_out)
        return seen('substitutes', [{k: s[k] for k in ('productId', 'name', 'brand', 'price', 'unitPrice', 'estimatedSavingPerPurchase', 'score')} for s in rows])

    @tool
    def calculate_budget(items: List[Amount], budget_won: Optional[float] = None) -> dict:
        """Total cost of products and quantities against a budget. Use this instead of adding prices yourself."""
        rows = [{'productId': a.productId, 'quantity': a.quantity, 'lineWon': _need(a.productId)['price'] * a.quantity} for a in items[:30]]
        total = sum(r['lineWon'] for r in rows)
        budget = budget_won or memory.profile(uid)['budget'] or store.get_persona(uid).get('budget')
        return seen('budget', {'lines': rows, 'totalWon': total, 'budgetWon': budget, 'remainingWon': budget - total if budget else None})

    @tool
    def prepare_shopping_list(items: List[Line]) -> dict:
        """Prepare (not buy) the proposed list. Code validates every line and returns what was accepted. Call once, last."""
        ctx.draft = drafts.build(sid, uid, [i.model_dump() for i in items], requested=ctx.requested, budget=ctx.budget, sold_out=ctx.sold_out)
        return seen('draft', {'items': [drafts.brief(i) for i in ctx.draft['items']], 'issues': ctx.draft['issues'], 'totalWon': ctx.draft['total'],
                              'budgetWon': ctx.draft['budget'], 'budgetNote': ctx.draft['budgetNote']})

    @tool
    def retrieve_previous_decisions(product_id: Optional[str] = None) -> list:
        """Earlier agent decisions and the customer's answers to them."""
        rows = memory.profile(uid)['decisions']
        if product_id:
            rows = [r for r in rows if product_id in r.get('productIds', [])]
        return seen('previous_decisions', rows[-8:])

    @tool
    def retrieve_event_context() -> dict:
        """The event being handled, the list suggested to this customer (NOT approved yet) and the list they approved."""
        from ..prepare import prepared_list
        current = ctx.cart or [{'productId': i['original']['productId'], 'quantity': i['quantity'], 'name': i['original']['name'], 'price': i['original']['price']}
                               for i in prepared_list(sid, uid) if i['buyNow']]
        return seen('event_context', {'event': ctx.event, 'suggestedListNotYetApproved': current, 'approvedList': memory.profile(uid)['confirmedList']})

    return [get_purchase_history, get_purchase_frequency, get_user_preferences, get_product_details, search_products, get_current_price,
            get_price_history, compare_unit_prices, find_substitutes, calculate_budget, prepare_shopping_list,
            retrieve_previous_decisions, retrieve_event_context]
