"""The Deep Agent pipeline with a scripted model: no network, no cost. Each test is one business guarantee."""
import asyncio
import uuid

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from server import store
from server.deep import actions, chat, events, memory, pipeline, scenarios


class Scripted(BaseChatModel):
    """Calls the tools a sensible model would, in order, then answers. `offered` records what it was allowed to see."""
    steps: list
    offered: list = []
    calls: int = 0

    @property
    def _llm_type(self):
        return 'scripted'

    def bind_tools(self, tools, **_):
        names = [getattr(t, 'name', None) or t.get('function', t).get('name') for t in tools]
        self.offered.append(names)
        return self

    def _generate(self, messages, stop=None, run_manager=None, **_):
        step = self.steps[min(self.calls, len(self.steps) - 1)]
        self.calls += 1
        name, args = step
        message = AIMessage(content='', tool_calls=[{'name': name, 'args': args, 'id': f'call-{uuid.uuid4().hex[:8]}'}])
        return ChatResult(generations=[ChatGeneration(message=message)])


def answer(outcome='PREPARE_RECOMMENDATION'):
    return ('AgentDecision', {'outcome': outcome, 'summary': '확인했어요.', 'reasons': ['구매 기록'], 'uncertainties': []})


def script(user, product, substitute=True):
    options = store.substitutes('probe', user, product)
    line = {'originalId': product, 'reason': '값이 올랐어요', 'quantity': 1}
    if substitute and options:
        line.update(recommendedId=options[0]['productId'], decision='SUBSTITUTE')
    return Scripted(steps=[('get_purchase_frequency', {'product_ids': [product]}), ('find_substitutes', {'product_id': product}),
                           ('prepare_shopping_list', {'items': [line]}), answer()])


@pytest.fixture(autouse=True)
def agent_dir(tmp_path, monkeypatch):
    monkeypatch.setenv('AGENT_DIR', str(tmp_path / 'agent'))


def session():
    return f'session-{uuid.uuid4().hex[:12]}'


def rise(user='hyewon'):
    return scenarios.events_for(user, 'price_rise')[0]


def run(coro):
    return asyncio.run(coro)


def test_price_rise_waits_for_approval_and_only_then_executes():
    sid, event = session(), rise()
    model = script('hyewon', event['product_id'])
    record = run(pipeline.handle(sid, event, model=model, dry_run=False))
    assert record['outcome'] == 'APPROVAL_REQUIRED' and record['status'] == 'AWAITING_APPROVAL'
    assert [c['tool'] for c in record['toolCalls']] == ['get_purchase_frequency', 'find_substitutes', 'prepare_shopping_list']
    action = actions.get(record['actionId'])
    assert action['status'] == 'PENDING' and memory.profile('hyewon')['confirmedList'] == []
    done = run(pipeline.decide(action['id'], sid, 'hyewon', 'approve', action['hash'], model=model))
    assert done['status'] == 'EXECUTED'
    with pytest.raises(actions.ActionError):
        run(pipeline.decide(action['id'], sid, 'hyewon', 'approve', action['hash'], model=model))
    assert [h['status'] for h in actions.get(action['id'])['history']] == ['PENDING', 'APPROVED', 'EXECUTED']


def test_the_agent_is_given_no_file_shell_or_subagent_tools():
    sid, event = session(), rise()
    model = script('hyewon', event['product_id'])
    run(pipeline.handle(sid, event, model=model))
    offered = {name for names in model.offered for name in names}
    assert 'find_substitutes' in offered
    assert not offered & {'ls', 'read_file', 'write_file', 'edit_file', 'glob', 'grep', 'execute', 'task', 'delete'}


def test_a_tool_outside_the_list_is_not_executed():
    sid, event = session(), rise()
    model = Scripted(steps=[('write_file', {'file_path': '/x', 'content': 'x'}), answer('NO_ACTION')])
    record = run(pipeline.handle(sid, event, model=model))
    assert record['toolCalls'][0] == {'tool': 'write_file', 'status': 'denied'} and record['actionId'] is None


def test_duplicate_events_never_reach_the_model():
    sid, event = session(), rise()
    model = script('hyewon', event['product_id'])
    run(pipeline.handle(sid, event, model=model))
    used = model.calls
    again = run(pipeline.handle(sid, event, model=model))
    renamed = run(pipeline.handle(sid, {**event, 'event_id': 'other-id'}, model=model))
    assert model.calls == used
    assert [again['status'], renamed['status']] == ['SUPPRESSED', 'SUPPRESSED'] and len(actions.listing(sid, 'hyewon')) == 1


def test_a_materially_different_price_is_evaluated_again():
    sid, event = session(), rise()
    model = script('hyewon', event['product_id'])
    run(pipeline.handle(sid, event, model=model))
    model.calls = 0
    second = run(pipeline.handle(sid, {**event, 'event_id': 'e2', 'previous_value': event['current_value'], 'current_value': event['current_value'] * 1.3}, model=model))
    assert second['agentRan']


@pytest.mark.parametrize('name, outcome', [('already_bought', 'WAIT'), ('small_change', 'NO_ACTION')])
def test_nothing_to_do_is_decided_by_code(name, outcome):
    model = Scripted(steps=[answer()])
    record = run(pipeline.handle(session(), scenarios.events_for('hyewon', name)[0], model=model))
    assert record['outcome'] == outcome and model.calls == 0 and record['actionId'] is None


def test_a_rejected_substitute_is_not_executed_and_not_offered_again():
    sid, event = session(), rise()
    original = event['product_id']
    model = script('hyewon', original)
    record = run(pipeline.handle(sid, event, model=model, dry_run=False))
    action = actions.get(record['actionId'])
    rejected = action['items'][0]['alternative']['productId']
    assert run(pipeline.decide(action['id'], sid, 'hyewon', 'reject', model=model))['status'] == 'REJECTED'
    with pytest.raises(actions.ActionError):
        run(pipeline.decide(action['id'], sid, 'hyewon', 'approve', action['hash'], model=model))
    from server.deep import draft
    assert rejected not in [s['productId'] for s in draft.allowed_substitutes(sid, 'hyewon', original)]
    built = draft.build(sid, 'hyewon', [{'originalId': original, 'recommendedId': rejected, 'decision': 'SUBSTITUTE', 'quantity': 1}])
    assert built['items'][0]['alternative'] is None


def test_edit_revalidates_and_the_old_approval_no_longer_fits():
    sid, event = session(), rise()
    model = script('hyewon', event['product_id'])
    record = run(pipeline.handle(sid, event, model=model))
    action = actions.get(record['actionId'])
    with pytest.raises(actions.ActionError) as other:
        run(pipeline.decide(action['id'], session(), 'hyewon', 'approve', action['hash'], model=model))
    assert other.value.status == 404
    edited = run(pipeline.decide(action['id'], sid, 'hyewon', 'edit', quantities={event['product_id']: 3}, model=model))
    assert edited['status'] == 'EDITED' and edited['hash'] != action['hash']
    with pytest.raises(actions.ActionError):
        run(pipeline.decide(action['id'], sid, 'hyewon', 'approve', action['hash'], model=model))
    assert run(pipeline.decide(action['id'], sid, 'hyewon', 'approve', edited['hash'], model=model))['status'] == 'EXECUTED'


def test_an_excluded_brand_cannot_be_put_back_by_the_model():
    sid = session()
    event = scenarios.events_for('hyewon', 'brand_exclusion')[0]
    product = rise()['product_id']
    model = Scripted(steps=[('prepare_shopping_list', {'items': [{'originalId': product, 'reason': '평소 상품', 'quantity': 1}]}), answer('ACTION_REQUIRED')])
    record = run(pipeline.handle(sid, event, model=model))
    assert record['items'] == [] and record['actionId'] is None
    assert any('빼기로' in x for x in record['issues'])


def test_budget_change_is_kept_and_limits_the_list():
    sid = session()
    due = [p for p in store.patterns('hyewon') if p['due']]
    lines = [{'originalId': p['productId'], 'reason': '살 때', 'quantity': p['typicalQuantity']} for p in due]
    model = Scripted(steps=[('prepare_shopping_list', {'items': lines}), answer()])
    event = {**scenarios.events_for('hyewon', 'budget_change')[0], 'current_value': 20000}
    record = run(pipeline.handle(sid, event, model=model))
    assert memory.profile('hyewon')['budget'] == 20000
    assert sum(i['lineTotal'] for i in record['items']) <= 20000


def test_a_model_failure_prepares_nothing_and_the_event_can_be_sent_again():
    class Broken(Scripted):
        def _generate(self, *a, **k):
            raise RuntimeError('model down')
    sid, event = session(), rise()
    failed = run(pipeline.handle(sid, event, model=Broken(steps=[answer()])))
    assert failed['status'] == 'FAILED' and failed['actionId'] is None and actions.listing(sid, 'hyewon') == []
    retried = run(pipeline.handle(sid, event, model=script('hyewon', event['product_id'])))
    assert retried['status'] == 'AWAITING_APPROVAL'


def test_chat_goes_through_the_deep_agent():
    product = rise()['product_id']
    model = script('hyewon', product, substitute=False)
    seen = []
    result = run(chat.run_deep_request(session(), 'hyewon', '요즘 우동 값이 부담인데 어떻게 할까', onEvent=seen.append, model=model))
    assert model.calls == 4 and result['items'][0]['original']['productId'] == product
    assert any(e['type'] == 'execution_mode' and e['mode'] == 'deep_agent' for e in seen) and seen[-1]['type'] == 'done'


def test_no_new_information_means_silence():
    from server.deep import watch
    sid = session()
    first, looked, baseline = watch.look(sid, 'hyewon')
    assert baseline and first == [] and looked > 0
    assert watch.look(sid, 'hyewon')[0] == []


def test_only_the_changed_fact_becomes_an_event_and_small_rises_add_up():
    from server.deep import watch
    sid, product = session(), rise()['product_id']
    watch.look(sid, 'hyewon')
    price = store.get_product(product)['price']
    assert watch.look(sid, 'hyewon', [{'productId': product, 'price': price * 1.06}])[0] == []
    found = watch.look(sid, 'hyewon', [{'productId': product, 'price': price * 1.12}])[0]
    assert [(e['event_type'], e['product_id']) for e in found] == [('price_increase', product)]
    assert watch.look(sid, 'hyewon', [{'productId': product, 'price': price * 1.12}])[0] == []


def test_a_price_that_goes_back_withdraws_the_proposal_without_a_model_call():
    sid, event = session(), rise()
    model = script('hyewon', event['product_id'])
    first = run(pipeline.handle(sid, event, model=model))
    used = model.calls
    back = run(pipeline.handle(sid, {**event, 'event_id': 'back', 'event_type': 'price_decrease',
                                     'previous_value': event['current_value'], 'current_value': event['previous_value']}, model=model))
    assert back['status'] == 'CORRECTED' and back['notify'] == 'now' and model.calls == used
    assert actions.get(first['actionId'])['status'] == 'CANCELLED'


def test_an_amount_without_a_source_is_not_told():
    sid, event = session(), rise()
    model = script('hyewon', event['product_id'])
    model.steps[-1] = ('AgentDecision', {'outcome': 'APPROVAL_REQUIRED', 'summary': '무려 98,765원을 아껴요.', 'reasons': ['98,765원 절약'], 'uncertainties': []})
    record = run(pipeline.handle(sid, event, model=model))
    assert '98,765' not in record['summary'] and record['reasons'] == [] and record['outcome'] == 'APPROVAL_REQUIRED'


def test_a_rejected_substitute_returns_only_when_the_usual_product_gets_clearly_dearer():
    product = rise()['product_id']
    price = store.get_product(product)['price']
    memory.reject_substitute('hyewon', product, 'some-substitute', price)
    assert 'some-substitute' in memory.rejected_for('hyewon', product)
    with store.with_simulated_price(product, price * 1.2):
        assert 'some-substitute' not in memory.rejected_for('hyewon', product)


def test_a_validated_list_survives_an_execution_limit():
    sid, event = session(), rise()
    model = script('hyewon', event['product_id'])
    model.steps = model.steps[:3] + [('get_current_price', {'product_id': event['product_id']})]
    record = run(pipeline.handle(sid, event, model=model))
    assert record['limitReached'] and record['status'] == 'AWAITING_APPROVAL' and record['items']


def test_a_sold_out_product_is_never_put_in_the_list():
    from server.deep import draft as drafts
    product = rise()['product_id']
    made = drafts.build(session(), 'hyewon', [{'originalId': product, 'quantity': 1}], sold_out=(product,))
    for item in made['items']:
        chosen = item['alternative'] if item['decision'] == 'SUBSTITUTE' else item['original']
        assert not (item['buyNow'] and chosen['productId'] == product)


def test_a_product_in_the_list_never_says_it_was_left_out():
    from server.deep import draft as drafts
    made = drafts.build(session(), 'hyewon', [{'originalId': rise()['product_id'], 'quantity': 1, 'reason': '예산 축소로 이번에 제외'}])
    assert all('제외' not in i['reason'] for i in made['items'] if i['buyNow'])


def test_several_waiting_proposals_become_one_and_nothing_waiting_is_silent():
    from datetime import datetime
    from server.deep import actions as acts, briefing, draft as drafts
    sid, now = session(), datetime(2026, 12, 22, 13, 0)
    assert briefing.build(sid, 'hyewon', now) is None
    ids = [p['productId'] for p in store.patterns('hyewon')[:2]]
    for n, product in enumerate(ids):
        made = drafts.build(sid, 'hyewon', [{'originalId': product, 'quantity': 1}], requested=True)
        acts.create(sid, 'hyewon', f'exe-b{n}', made, True)
        memory.update('executions.json', [], lambda rows, n=n: rows.append({'executionId': f'exe-b{n}', 'sessionId': sid, 'notify': 'digest',
                                                                           'event': {'user_id': 'hyewon'}}))
    record = briefing.build(sid, 'hyewon', now)
    assert record and len(record['mergedFrom']) == 2 and record['usage']['modelCalls'] == 0
    assert len([a for a in acts.listing(sid, 'hyewon') if a['status'] in acts.OPEN]) == 1
    assert briefing.build(sid, 'hyewon', now) is None
    done = run(pipeline.decide(record['actionId'], sid, 'hyewon', 'approve', acts.get(record['actionId'])['hash']))
    assert done['status'] == 'EXECUTED'


def test_a_scheduled_hour_is_due_once():
    from datetime import datetime
    from server.deep import briefing
    sid = session()
    assert not briefing.due(sid, 'hyewon', datetime(2026, 12, 22, 7, 0))
    assert briefing.due(sid, 'hyewon', datetime(2026, 12, 22, 13, 5))
    briefing.build(sid, 'hyewon', datetime(2026, 12, 22, 13, 5))
    assert not briefing.due(sid, 'hyewon', datetime(2026, 12, 22, 17, 59))
    assert briefing.due(sid, 'hyewon', datetime(2026, 12, 22, 18, 0))


def test_weekly_and_essential_products_are_watched_more_closely():
    assert events.min_change({'expectedIntervalDays': 7}) == events.min_change() / 2
    assert events.min_change({'expectedIntervalDays': 21}) == events.min_change()
    assert events.min_change({'expectedIntervalDays': 21}, essential=True) == events.min_change() / 2


def test_many_events_at_once_do_not_lock_the_store():
    event = {**rise(), 'previous_value': 100, 'current_value': 103}

    async def many():
        return await asyncio.gather(*(pipeline.handle(f'parallel-session-{n}', {**event, 'event_id': f'p{n}'}) for n in range(40)))
    assert [r['status'] for r in run(many()) if r['status'] == 'FAILED'] == []
