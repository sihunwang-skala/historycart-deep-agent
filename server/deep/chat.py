"""Chat on the Deep Agent. Short commands stay with code (no model); everything else goes to the agent.

The result has the same shape as before, so the React screens work unchanged."""
import os
import re

from .. import errands, store
from ..cancel import race
from ..orchestrator.orchestrator import Run, finish
from ..request import normalize_amounts
from . import memory
from .agent import build_agent, usage_of
from .context import RunContext
from .model import build_model, model_name, provider
from .pipeline import checkpoints, tracing_on


def enabled():
    """Deep Agents is the runtime; AGENT_RUNTIME=legacy keeps the former orchestrator for comparison."""
    return os.environ.get('AGENT_RUNTIME', 'deep') != 'legacy'


def _thread(session_id, user_id, fresh):
    def change(all_):
        key = f'{session_id}:{user_id}'
        all_[key] = all_.get(key, 0) + (1 if fresh or key not in all_ else 0)
        return f'chat:{key}:{all_[key]}'
    return memory.update('threads.json', {}, change)


def _decision(messages):
    """The decision of this turn only: a stored one from an earlier turn is not an answer to this message."""
    for m in reversed(messages):
        if m.type == 'human':
            return None
        for call in getattr(m, 'tool_calls', None) or []:
            if call['name'] == 'AgentDecision':
                return call['args']
    return None


async def run_deep_request(sessionId, userId, message, previous='', overrides=None, cart=None, context=None, onEvent=None, signal=None, model=None, **_):
    overrides, cart, context = overrides or {}, cart or [], context or {}
    run = Run(sessionId, userId, None, onEvent, signal, None)
    run.emit({'type': 'run_start', 'message': message})
    message = normalize_amounts(re.split(r'\s*(?:(?:말씀하신|물어보신) ?\d+가지|■)', message)[0].strip() or message)
    done = None if overrides else errands.run(message, sessionId, userId, cart, context)
    if done:
        run.emit({'type': 'execution_mode', 'mode': 'code', 'reason': '여러 문장의 부탁을 코드가 목록과 기록으로 처리함'})
        run.asked, run.talk = True, done['context']
        return finish(run, {'answer': done['answer'], 'ops': done['ops'], 'items': [], 'uncertainties': [], 'found': []})
    run.message, run.previous, run.context, run.asked = message, previous, context, True
    run.emit({'type': 'execution_mode', 'mode': 'deep_agent', 'reason': 'Deep Agent가 도구로 기록을 확인해 처리함'})
    current = [{'productId': c['productId'], 'quantity': c.get('quantity', 1), 'name': (store.get_product(c['productId']) or {}).get('name')} for c in cart]
    ctx = RunContext(sessionId, userId, requested=True, cart=current, budget=overrides.get('budget') or overrides.get('budgetWon'))
    ask = f'{message}\n\n(지금 장바구니: {current})' if current else message
    async with checkpoints() as saver:
        agent = build_agent(model or build_model(), ctx, saver)
        run.emit({'type': 'runtime', 'provider': provider(), 'model': model_name() if model is None else 'scripted-test-model'})
        config = {'configurable': {'thread_id': _thread(sessionId, userId, not previous)}, 'recursion_limit': 200, 'run_name': 'historycart-chat',
                  'tags': ['historycart', 'chat'], 'metadata': {'user_id': userId, 'run_id': run.run_id}}
        work = agent.ainvoke({'messages': [{'role': 'user', 'content': ask}]}, config)
        out = await (race(work, signal) if signal else work)
    for call in ctx.tool_calls:
        run.emit({'type': 'tool_call', 'tool': call['tool'], 'status': call['status'], 'worker': 'grocery-personal-agent'})
    decision = _decision(out['messages'])
    if decision is None and ctx.draft:
        decision = {'summary': '확인한 기록으로 목록을 준비했어요.', 'uncertainties': ['설명을 끝까지 만들지 못했어요.']}
    if decision is None:
        run.emit({'type': 'agent_usage', 'usage': usage_of(out['messages'])})
        return finish(run, {'answer': '이번에는 끝까지 확인하지 못했어요. 목록은 바꾸지 않았어요.', 'items': [], 'uncertainties': [], 'keepList': True})
    run.emit({'type': 'agent_usage', 'usage': usage_of(out['messages']), 'outcome': decision.get('outcome'), 'traced': tracing_on()})
    draft = ctx.draft or {'items': [], 'budgetNote': None}
    answer = '\n'.join(x for x in (decision.get('summary'), draft.get('budgetNote')) if x)
    return finish(run, {'answer': answer, 'items': draft['items'], 'uncertainties': list(decision.get('uncertainties') or []),
                        **({} if draft['items'] else {'keepList': True})})
