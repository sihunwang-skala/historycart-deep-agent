"""Prepared actions and their approval states. Only code moves an action; the model has no way to."""
import hashlib
import json
import uuid

from ..jsutil import now_iso
from . import memory

OPEN = ('PENDING', 'EDITED')
FINAL = ('REJECTED', 'CANCELLED', 'EXECUTED', 'FAILED')


class ActionError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def payload_hash(items):
    body = [[i['original']['productId'], i['quantity'], i['decision'], (i.get('alternative') or {}).get('productId'), i['original']['price'], i['buyNow']] for i in items]
    return hashlib.sha256(json.dumps(body).encode()).hexdigest()[:16]


def create(session_id, user_id, execution_id, draft, dry_run, trigger=None):
    action = {'id': f'act-{uuid.uuid4().hex[:12]}', 'sessionId': session_id, 'userId': user_id, 'executionId': execution_id, 'status': 'PENDING',
              'items': draft['items'], 'total': draft['total'], 'saving': draft['saving'], 'budget': draft['budget'], 'hash': payload_hash(draft['items']),
              'dryRun': dry_run, 'trigger': trigger or {}, 'createdAt': now_iso(), 'history': [{'status': 'PENDING', 'at': now_iso()}]}
    memory.update('actions.json', {}, lambda all_: all_.__setitem__(action['id'], action))
    return action


def get(action_id, session_id=None, user_id=None):
    action = memory.read('actions.json', {}).get(action_id)
    # Another account's action is reported as missing, not as forbidden.
    if not action or (session_id and action['sessionId'] != session_id) or (user_id and action['userId'] != user_id):
        raise ActionError('해당하는 제안이 없어요.', 404)
    return action


def move(action_id, to, allowed_from, expected_hash=None, **changes):
    """Atomic state change: the check and the write happen under one lock, so a second approval finds it moved."""
    def change(all_):
        action = all_[action_id]
        if action['status'] not in allowed_from:
            raise ActionError(f"이미 처리된 제안이에요 ({action['status']}).")
        if expected_hash is not None and action['hash'] != expected_hash:
            raise ActionError('제안 내용이 바뀌었어요. 다시 확인해 주세요.')
        action.update({'status': to, **changes})
        action['history'].append({'status': to, 'at': now_iso()})
        return dict(action)
    return memory.update('actions.json', {}, change)


def listing(session_id, user_id):
    rows = [a for a in memory.read('actions.json', {}).values() if a['sessionId'] == session_id and a['userId'] == user_id]
    return sorted(rows, key=lambda a: a['createdAt'], reverse=True)


def forget(session_id, user_id):
    memory.update('actions.json', {}, lambda all_: [all_.pop(k) for k, a in list(all_.items()) if a['sessionId'] == session_id and a['userId'] == user_id])
