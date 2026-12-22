"""Long-term memory, keyed by user_id (conversation state is keyed by thread_id in the checkpointer).

Permanent: budget, household, rejected substitutes, decision history, confirmed list.
Temporary exclusions and brand/product exclusions stay in the existing feedback store."""
import json
import os
import threading
from pathlib import Path

from ..analytics import PRICE_RISE_THRESHOLD
from ..jsutil import now_iso
from .. import store

_lock = threading.RLock()


def data_dir():
    return Path(os.environ.get('AGENT_DIR') or Path(store.feedback_dir) / 'agent')


def read(name, default):
    try:
        return json.loads((data_dir() / name).read_text('utf8'))
    except (OSError, ValueError):
        return default


def write(name, value):
    with _lock:
        data_dir().mkdir(parents=True, exist_ok=True)
        temp = data_dir() / f'{name}.{os.getpid()}.tmp'
        temp.write_text(json.dumps(value, ensure_ascii=False, default=str), 'utf8')
        os.replace(temp, data_dir() / name)


def update(name, default, change):
    """Read, change and write as one step."""
    with _lock:
        value = read(name, default)
        out = change(value)
        write(name, value)
        return out


def empty():
    return {'budget': None, 'household': None, 'rejectedSubstitutes': {}, 'decisions': [], 'confirmedList': []}


def profile(user_id):
    return {**empty(), **read('memory.json', {}).get(user_id, {})}


def _change(user_id, fn):
    def apply(all_):
        mine = {**empty(), **all_.get(user_id, {})}
        fn(mine)
        all_[user_id] = mine
    update('memory.json', {}, apply)


def set_value(user_id, key, value):
    _change(user_id, lambda m: m.__setitem__(key, value))


def reject_substitute(user_id, original_id, candidate_id, price_then):
    """One pair, with the usual product's price at that moment. It is not a permanent exclusion."""
    _change(user_id, lambda m: m['rejectedSubstitutes'].setdefault(original_id, {}).__setitem__(candidate_id, price_then))


def remember_decision(user_id, record):
    _change(user_id, lambda m: m.__setitem__('decisions', [*m['decisions'], {**record, 'at': now_iso()}][-50:]))


def rejected_for(user_id, original_id):
    """Rejected substitutes still out: they come back only if the usual product got clearly dearer since the rejection."""
    product = store.get_product(original_id)
    change = float(os.environ.get('EVENT_PRICE_CHANGE', PRICE_RISE_THRESHOLD))
    return {candidate for candidate, then in profile(user_id)['rejectedSubstitutes'].get(original_id, {}).items()
            if not product or product['price'] < then * (1 + change) - 1e-9}


def reset(user_id):
    update('memory.json', {}, lambda all_: all_.pop(user_id, None))
