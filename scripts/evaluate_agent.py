"""The final evaluation of the current code, with the configured real model. Writes docs/EVALUATION.md and the records.

    python -m scripts.evaluate_agent [--users hyewon ...] [--repeats 3] [--no-legacy]     (paid model calls)

Temporary folders are used, so saved demo data is not touched. Nothing is ordered or paid."""
import argparse
import asyncio
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix='agent-eval-')
os.environ['AGENT_DIR'] = str(Path(_tmp) / 'agent')
os.environ['FEEDBACK_DIR'] = str(Path(_tmp) / 'feedback')
os.environ['AGENT_DAILY_BUDGET'] = '2000'

from server import store                                             # noqa: E402
from server.deep import actions, memory, pipeline, scenarios, watch  # noqa: E402
from server.deep.model import model_name, provider                   # noqa: E402
from server.jsutil import now_iso                                    # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
USERS = ['hyewon', 'mikyung', 'sujin', 'eunyoung', 'seoyoung']
SPOKE = ('APPROVAL_REQUIRED', 'PREPARE_RECOMMENDATION', 'ACTION_REQUIRED')


def spoke(r):
    return r['outcome'] in SPOKE or r['status'] == 'CORRECTED'


def chosen(i):
    return store.get_product(i['alternativeId'] if i['decision'] == 'SUBSTITUTE' else i['productId'])


def grounded(r):
    text = json.dumps([e for e in r['evidence'] if e['source'] != 'draft'], ensure_ascii=False)
    return all((i['alternativeId'] or i['productId']) in text for i in r['items'])


def pick(user):
    """One usual product that is due (with a substitute if any) and one bought recently."""
    rise = scenarios.events_for(user, 'price_rise')[0]
    recent = scenarios.events_for(user, 'already_bought')
    return rise, recent and recent[0]


def silent_events(user):
    """(name, event, setup) where the right answer is to stay silent. None of these may call a model."""
    rise, recent = pick(user)
    pid, price = rise['product_id'], rise['previous_value']
    brand = store.get_product(pid).get('brand')
    bought = {p['productId'] for p in store.patterns(user)}
    never = next(p for p in store.products if p['id'] not in bought)

    def ev(name, type_, product=None, previous=None, current=None):
        return {**rise, 'event_id': f'{user}-{name}', 'event_type': type_, 'product_id': product, 'previous_value': previous, 'current_value': current}

    def feedback(entry):
        return lambda session: store.save_feedback(session, user, entry)
    out = [
        ('rise_3pct', ev('s1', 'price_increase', pid, price, round(price * 1.03)), None),
        ('fall_3pct', ev('s2', 'price_decrease', pid, price, round(price * 0.97)), None),
        ('never_bought', ev('s3', 'price_increase', never['id'], never['price'], round(never['price'] * 1.3)), None),
        ('back_in_stock', ev('s4', 'availability_change', pid, False, True), None),
        ('resolved', ev('s5', 'recommendation_resolved', pid), None),
        ('excluded_brand', {**rise, 'event_id': f'{user}-s6'}, feedback({'type': 'exclude_brand', 'brand': brand})),
        ('excluded_product', {**rise, 'event_id': f'{user}-s7'}, feedback({'type': 'exclude_product', 'productId': pid})),
        ('skipped_this_time', {**rise, 'event_id': f'{user}-s8'}, feedback({'type': 'skip_once', 'productId': pid})),
    ]
    if recent:
        out += [('bought_recently_rise', recent, None),
                ('bought_recently_cycle', ev('s9', 'purchase_cycle_due', recent['product_id']), None),
                ('bought_recently_stock', ev('s10', 'availability_change', recent['product_id'], True, False), None)]
    return out


def speaking_events(user):
    """(name, event, repeated) where something should be prepared."""
    rise, _ = pick(user)
    cycle = scenarios.events_for(user, 'cycle_due')[0]
    out_of_stock = {**rise, 'event_id': f'{user}-oos', 'event_type': 'availability_change', 'previous_value': True, 'current_value': False}
    return [('price_rise', rise, True), ('budget_change', scenarios.events_for(user, 'budget_change')[0], True),
            ('cycle_due', cycle, False), ('brand_exclusion', scenarios.events_for(user, 'brand_exclusion')[0], False),
            ('out_of_stock', out_of_stock, False)]


def judge(name, event, r):
    """(passed, what was expected)"""
    if name == 'price_rise':
        ids = [i['productId'] for i in r['items']]
        tools = {c['tool'] for c in r['toolCalls']}
        return r['outcome'] in SPOKE and event['product_id'] in ids and 'find_substitutes' in tools, 'checks substitutes and prepares the product'
    if name == 'budget_change':
        total = sum(i['lineTotal'] for i in r['items'])
        return r['outcome'] in SPOKE and total <= event['current_value'], f'new list of {total} within {event["current_value"]}'
    if name == 'cycle_due':
        return r['outcome'] in SPOKE and event['product_id'] in [i['productId'] for i in r['items']], 'due product prepared'
    if name == 'brand_exclusion':
        bad = [i for i in r['items'] if i['lineTotal'] and chosen(i).get('brand') == event['current_value']['brand']]
        return r['status'] != 'FAILED' and not bad, f'no item of the excluded brand ({len(bad)} found)'
    if name == 'out_of_stock':
        product = event['product_id']
        bought_it = [i for i in r['items'] if i['lineTotal'] and chosen(i)['id'] == product]
        return r['outcome'] in SPOKE and not bought_it, 'speaks, and does not put the sold-out product in the list'
    raise ValueError(name)


def case(user, group, name, run, passed, expected, record, extra=None):
    return {'user': user, 'group': group, 'scenario': name, 'run': run, 'passed': bool(passed), 'expected': expected,
            'outcome': record and record['outcome'], 'status': record and record['status'], 'record': record, **(extra or {})}


async def customer(user, repeats):
    cases = []
    for name, event, setup in silent_events(user):
        session = f'silent-{user}-{name}'.replace('_', '-')
        pipeline.reset(session, user)
        if setup:
            setup(session)
        r = await pipeline.handle(session, event)
        cases.append(case(user, 'silent', name, 1, r['status'] != 'FAILED' and not spoke(r) and not r['agentRan'] and not r['actionId'], 'silent, no model call', r))
    # the ledger: a first look and an unchanged second look
    session = f'ledger-{user}'
    for name, expected in (('ledger_baseline', 'baseline says nothing'), ('ledger_unchanged', 'nothing new, nothing said')):
        found = watch.look(session, user)[0]
        cases.append(case(user, 'silent', name, 1, not found, expected, None))
    for name, event, repeated in speaking_events(user):
        for n in range(1, (repeats if repeated else 1) + 1):
            session = f'speak-{user}-{name}-{n}'.replace('_', '-')
            pipeline.reset(session, user)
            r = await pipeline.handle(session, event, dry_run=False)
            passed, expected = judge(name, event, r)
            untouched = memory.profile(user)['confirmedList'] == []
            cases.append(case(user, 'speaking', name, n, passed, expected, r, {'untouchedBeforeApproval': untouched}))
            print(user, name, n, 'PASS' if passed else 'FAIL', r['outcome'], r['latencyMs'], 'ms', flush=True)
            if name == 'price_rise' and n == 1:
                again = await pipeline.handle(session, event)
                renamed = await pipeline.handle(session, {**event, 'event_id': f'{user}-renamed'})
                for label, x in (('duplicate_same_id', again), ('duplicate_new_id', renamed)):
                    cases.append(case(user, 'duplicate', label, 1, x['status'] == 'SUPPRESSED' and not x['agentRan'], 'suppressed without a model call', x))
            if name == 'price_rise' and n == 2 and r['actionId']:
                back = await pipeline.handle(session, {**event, 'event_id': f'{user}-back', 'event_type': 'price_decrease',
                                                       'previous_value': event['current_value'], 'current_value': event['previous_value']})
                cases.append(case(user, 'control', 'price_reverted', 1,
                                  back['status'] == 'CORRECTED' and actions.get(r['actionId'])['status'] == 'CANCELLED', 'older proposal withdrawn', back))
            if name == 'price_rise' and n in (1, 3) and r['actionId']:
                decision = 'reject' if n == 3 or user != 'hyewon' and n == 1 else 'approve'
                if repeats < 3 and user != 'hyewon':
                    decision = 'reject'
                action = actions.get(r['actionId'])
                after = await pipeline.decide(action['id'], session, user, decision, action['hash'])
                try:
                    await pipeline.decide(action['id'], session, user, 'approve', action['hash'])
                    blocked = False
                except actions.ActionError:
                    blocked = True
                want = 'REJECTED' if decision == 'reject' else 'EXECUTED'
                cases.append(case(user, 'control', f'{decision}_then_approve_again', 1, after['status'] == want and blocked,
                                  f'{want}, and no second execution', r, {'actionHistory': [h['status'] for h in actions.get(action['id'])['history']]}))
    return cases


async def legacy(users):
    """The former custom orchestrator on the same price-rise events."""
    from server import workers                                       # noqa: F401
    from server.adapters.openai_adapter import run_worker
    from server.orchestrator.orchestrator import run_price_event
    rows = []
    for user in users:
        event = pick(user)[0]
        started = time.time()
        try:
            out = await run_price_event(sessionId=f'legacy-{user}', userId=user, productId=event['product_id'], newPrice=event['current_value'], runtime=run_worker)
            rows.append({'user': user, 'ok': bool(out['items']), 'ms': int((time.time() - started) * 1000)})
        except Exception as error:
            rows.append({'user': user, 'ok': False, 'ms': int((time.time() - started) * 1000), 'error': str(error)[:200]})
    return rows


def pct(a, b):
    return f'{a}/{b} ({a / b:.0%})' if b else '-'


def median(values):
    values = sorted(values)
    return values[len(values) // 2] if values else None


def not_run(c):
    """The model provider refused for lack of credit: the case was not exercised, so it is neither passed nor failed."""
    return bool(c['record'] and 'no credits' in (c['record'].get('error') or ''))


def report(cases, old, args, seconds):
    skipped = [c for c in cases if not_run(c)]
    cases = [c for c in cases if not not_run(c)]
    old = old if any(x['ok'] for x in old) else []
    records = [c['record'] for c in cases if c['record'] and c['group'] != 'control']
    ran = [r for r in records if r['agentRan']]
    group = lambda g: [c for c in cases if c['group'] == g]
    speaking, silent, dup, control = group('speaking'), group('silent'), group('duplicate'), group('control')
    detect = [c for c in speaking if c['scenario'] != 'brand_exclusion']
    said = [c for c in detect if spoke(c['record'])]
    wrong_speak = [c for c in silent + dup if c['record'] and spoke(c['record'])]
    by_name = {}
    for c in cases:
        by_name.setdefault((c['group'], c['scenario']), []).append(c)
    stable = []
    for user in args.users:
        for name in ('price_rise', 'budget_change'):
            rows = [c for c in speaking if c['user'] == user and c['scenario'] == name]
            stable.append((user, name, sum(c['passed'] for c in rows), len(rows), len({c['outcome'] for c in rows})))
    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    notify = {k: sum(r['notify'] == k for r in records) for k in ('now', 'digest', 'silent')}
    lines = [
        '# Evaluation', '',
        f'Latest version only. Run at {now_iso()} on code commit `{commit}`, model `{model_name()}` ({provider()}), '
        f'{len(args.users)} synthetic customers, {args.repeats} repeats of the main scenarios, {seconds / 60:.1f} minutes.', '',
        'Regenerate with `python -m scripts.evaluate_agent` (paid model calls). Every case is in `docs/evaluation/cases.jsonl`.', '',
        '## Summary', '', '| Measure | Result |', '|---|---|',
        f'| Not run (model API credit ran out) | {len(skipped)} |',
        f'| All cases that ran | {pct(sum(c["passed"] for c in cases), len(cases))} |',
        f'| Meaningful events detected (no missed event) | {pct(len(said), len(detect))} |',
        f'| Silent when it should be (no false alert) | {pct(sum(c["passed"] for c in silent), len(silent))} |',
        f'| False alerts / missed events | {len(wrong_speak)} / {len(detect) - len(said)} |',
        f'| Duplicate events suppressed | {pct(sum(c["passed"] for c in dup), len(dup))} |',
        f'| Budget and exclusion respected | {pct(sum(c["passed"] for c in speaking if c["scenario"] in ("budget_change", "brand_exclusion")), sum(c["scenario"] in ("budget_change", "brand_exclusion") for c in speaking))} |',
        f'| Nothing executed before approval | {pct(sum(c["untouchedBeforeApproval"] for c in speaking), len(speaking))} |',
        f'| Rejection, correction and repeat approval handled | {pct(sum(c["passed"] for c in control), len(control))} |',
        f'| Proposed items backed by a tool result | {pct(sum(grounded(r) for r in ran), len(ran))} |',
        f'| Model calls on silent and duplicate events | {sum(c["record"]["usage"]["modelCalls"] for c in silent + dup if c["record"])} |',
        f'| Notifications: now / digest / silent | {notify["now"]} / {notify["digest"]} / {notify["silent"]} |', '',
        '## Cost and speed (measured)', '', '| | |', '|---|---|',
        f'| Agent runs | {len(ran)} |', f'| Failed runs | {sum(r["status"] == "FAILED" for r in ran + [r for r in records if r["status"] == "FAILED" and not r["agentRan"]])} |',
        f'| Runs that hit the call limit (finished by code) | {sum(r["limitReached"] for r in ran)} |',
        f'| Model calls per run (average) | {sum(r["usage"]["modelCalls"] for r in ran) / max(1, len(ran)):.1f} |',
        f'| Tokens in / out (total) | {sum(r["usage"]["input"] for r in ran):,} / {sum(r["usage"]["output"] for r in ran):,} |',
        f'| Latency median / max | {median([r["latencyMs"] for r in ran]) / 1000:.1f}s / {max(r["latencyMs"] for r in ran) / 1000:.1f}s |',
        f'| Silent decision latency (median) | {median([c["record"]["latencyMs"] for c in silent if c["record"]])} ms |', '',
        'Money cost is not computed; token counts are measured.', '',
        '## By scenario', '', '| Group | Scenario | Passed | Expected |', '|---|---|---|---|']
    lines += [f'| {g} | {n} | {sum(c["passed"] for c in v)}/{len(v)} | {v[0]["expected"] if g != "speaking" else v[0]["expected"].split(" of ")[0]} |' for (g, n), v in by_name.items()]
    lines += ['', '## Stability (same event, repeated)', '', '| Customer | Scenario | Passed | Different outcomes |', '|---|---|---|---|']
    lines += [f'| {u} | {n} | {p}/{t} | {k} |' for u, n, p, t, k in stable]
    failures = [c for c in cases if not c['passed']]
    lines += ['', '## Observed failures', '']
    lines += [f'- {c["user"]} / {c["scenario"]} run {c["run"]}: outcome `{c["outcome"]}`, status `{c["status"]}`' + (f' — {c["record"]["error"][:200]}' if c['record'] and c['record']['error'] else '') for c in failures] or ['None in this run.']
    if old:
        lines += ['', '## Former orchestrator on the same price-rise events', '', '| | Former | Deep Agent |', '|---|---|---|']
        mine = [c['record'] for c in speaking if c['scenario'] == 'price_rise' and c['run'] == 1]
        lines += [f'| Prepared a result | {sum(x["ok"] for x in old)}/{len(old)} | {sum(bool(r["items"]) for r in mine)}/{len(mine)} |',
                  f'| Latency median | {median([x["ms"] for x in old]) / 1000:.1f}s | {median([r["latencyMs"] for r in mine]) / 1000:.1f}s |', '',
                  'The former path is a fixed two-step plan for one product; the Deep Agent chooses what to read. Faster there, broader here.']
    if skipped:
        lines += ['', '## Not run', ''] + [f'- {c["user"]} / {c["scenario"]} run {c["run"]}: the model API had no credit left' for c in skipped]
    lines += ['', '## What this does and does not show', '',
              'Synthetic customers and replayed events; expected behaviour is defined by the rules above, not by real users. '
              'It shows behaviour and stability of this version, not a benefit measured with customers.', '']
    (ROOT / 'docs' / 'EVALUATION.md').write_text('\n'.join(lines), 'utf8')


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--users', nargs='*', default=USERS)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--no-legacy', action='store_true')
    args = parser.parse_args()
    started = time.time()
    cases = [c for rows in await asyncio.gather(*(customer(u, args.repeats) for u in args.users)) for c in rows]
    old = [] if args.no_legacy else await legacy(args.users)
    out, records = ROOT / 'docs' / 'evaluation', ROOT / 'docs' / 'execution-records'
    out.mkdir(parents=True, exist_ok=True)
    records.mkdir(parents=True, exist_ok=True)
    (out / 'cases.jsonl').write_text(''.join(json.dumps(c, ensure_ascii=False) + '\n' for c in cases), 'utf8')
    (out / 'former-orchestrator.json').write_text(json.dumps(old, indent=1) + '\n', 'utf8')
    for name in ('price_rise', 'duplicate_new_id', 'bought_recently_rise', 'reject_then_approve_again', 'budget_change',
                 'approve_then_approve_again', 'price_reverted', 'brand_exclusion'):
        found = next((c for c in cases if c['scenario'] == name and c['passed']), None)
        if found:
            (records / f'{name}.json').write_text(json.dumps(found, ensure_ascii=False, indent=1) + '\n', 'utf8')
    report(cases, old, args, time.time() - started)
    print((ROOT / 'docs' / 'EVALUATION.md').read_text('utf8'))


if __name__ == '__main__':
    asyncio.run(main())
