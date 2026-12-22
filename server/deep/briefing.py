"""One briefing for the changes that could wait: several small proposals become a single list to decide on.

No model call: the items were already chosen and checked. An empty or single-item queue says nothing new."""
import os

from .. import store
from ..jsutil import now_iso
from . import actions, draft as drafts, memory


def hours():
    return [int(h) for h in os.environ.get('AGENT_BRIEFING_HOURS', '8,13,18').split(',') if h.strip()]


def due(session_id, user_id, now):
    """A scheduled hour has passed since the last briefing. Checked when the app is opened; nothing is pushed."""
    last = memory.read('briefings.json', {}).get(f'{session_id}|{user_id}', '')
    passed = [h for h in hours() if h <= now.hour]
    return bool(passed) and last < now.strftime('%Y-%m-%dT') + f'{max(passed):02d}'


def waiting(session_id, user_id):
    """Open proposals that were not urgent."""
    later = {r['executionId'] for r in memory.read('executions.json', []) if r.get('notify') == 'digest'}
    return [a for a in actions.listing(session_id, user_id) if a['status'] in actions.OPEN and a['executionId'] in later]


def build(session_id, user_id, now):
    """Merge the waiting proposals into one. Returns the record to show, or None when there is nothing to combine."""
    memory.update('briefings.json', {}, lambda all_: all_.__setitem__(f'{session_id}|{user_id}', now.strftime('%Y-%m-%dT%H')))
    queued = waiting(session_id, user_id)
    if len(queued) < 2:
        return None
    lines, sold_out = {}, set()
    for action in reversed(queued):          # oldest first, so the newest proposal for a product wins
        trigger = action.get('trigger') or {}
        if trigger.get('event_type') == 'availability_change' and trigger.get('current_value') in (False, 0):
            sold_out.add(trigger.get('product_id'))
        for item in action['items']:
            if item['buyNow'] or item['decision'] == 'SUBSTITUTE':
                lines[item['original']['productId']] = {
                    'originalId': item['original']['productId'], 'quantity': item['quantity'], 'decision': item['decision'], 'reason': item['reason'],
                    'recommendedId': (item['alternative'] or {}).get('productId') if item['decision'] == 'SUBSTITUTE' else None}
    draft = drafts.build(session_id, user_id, list(lines.values()), requested=True, sold_out=tuple(sold_out))
    if not drafts.needs_approval(draft):
        return None
    execution_id = f'brf-{actions.uuid.uuid4().hex[:12]}'
    for action in queued:
        actions.move(action['id'], 'CANCELLED', actions.OPEN, withdrawn='merged into a briefing')
    action = actions.create(session_id, user_id, execution_id, draft, all(a['dryRun'] for a in queued), trigger={'event_type': 'briefing'})
    text = f"미뤄 둔 {len(queued)}건을 목록 하나로 묶었어요. {len(draft['items'])}개 상품, 합계 {draft['total']:,}원이에요."
    record = {'executionId': execution_id, 'sessionId': session_id, 'at': now_iso(), 'notify': 'digest',
              'event': {'event_id': execution_id, 'event_type': 'briefing', 'user_id': user_id, 'product_id': None}, 'outcome': 'APPROVAL_REQUIRED', 'status': 'AWAITING_APPROVAL',
              'summary': text, 'reasons': [], 'evidence': [], 'toolCalls': [], 'usage': {'modelCalls': 0, 'input': 0, 'output': 0},
              'items': [drafts.brief(i) for i in draft['items']], 'actionId': action['id'], 'agentRan': False, 'latencyMs': 0, 'traceId': None,
              'mergedFrom': [a['executionId'] for a in queued]}
    memory.update('executions.json', [], lambda rows: rows.append(record))
    return record
