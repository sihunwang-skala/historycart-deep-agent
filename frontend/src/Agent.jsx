import React, { useEffect, useState } from 'react';
import { getJson, postJson, won, sessionId } from './api.js';

const userId = new URLSearchParams(location.search).get('user') ?? 'hyewon';
const STATUS = { ANALYZING: '분석 중', AWAITING_APPROVAL: '승인 대기', RECOMMENDED: '추천 준비됨', NO_ACTION: '개입 안 함', SUPPRESSED: '중복', FAILED: '실패', CORRECTED: '정정' };
const NOTIFY = { now: '지금 알림', digest: '묶음 브리핑', silent: '조용히 기록' };
const ACTION = { PENDING: '승인 대기', EDITED: '승인 대기 (수정함)', APPROVED: '승인됨', REJECTED: '거절함', CANCELLED: '취소됨', EXECUTED: '완료', FAILED: '실행 안 함' };
const EVENT = { price_increase: '가격 상승', price_decrease: '가격 하락', purchase_cycle_due: '살 때가 됨', seasonal_opportunity: '제철', availability_change: '품절', preference_update: '취향 변경', budget_change: '예산 변경', recommendation_resolved: '이미 해결', briefing: '묶음 브리핑' };

function changed(e) {
  if (e.event_type.startsWith('price_')) return `${won(e.previous_value)} → ${won(e.current_value)}`;
  if (e.event_type === 'budget_change') return `${e.previous_value ? won(e.previous_value) : '-'} → ${won(e.current_value)}`;
  if (e.event_type === 'preference_update') return [e.current_value.type, e.current_value.brand, e.current_value.value].filter(Boolean).join(' ');
  return '';
}

function Proposal({ action, run }) {
  const [quantities, setQuantities] = useState({});
  const open = action.status === 'PENDING' || action.status === 'EDITED';
  const rows = action.items.filter((i) => i.buyNow || i.decision === 'SUBSTITUTE');
  return (
    <div className="agent-proposal">
      <b>{ACTION[action.status]}</b>
      <ul>
        {rows.map((i) => {
          const id = i.original.productId;
          const chosen = i.decision === 'SUBSTITUTE' ? i.alternative : i.original;
          return (
            <li key={id}>
              {i.decision === 'SUBSTITUTE' && <span>{i.original.name} → </span>}{chosen.name} · {won(chosen.price)}
              {open ? <input type="number" min="0" max="10" aria-label={`${chosen.name} quantity`} value={quantities[id] ?? i.quantity} onChange={(e) => setQuantities({ ...quantities, [id]: Number(e.target.value) })} /> : ` × ${i.quantity}`}
              <small>{i.reason}</small>
            </li>
          );
        })}
      </ul>
      <p>예상 금액 {won(action.total)}{action.saving ? ` · 절약 ${won(action.saving)}` : ''}{action.budget ? ` · 예산 ${won(action.budget)} ${action.total > action.budget ? '초과' : '이내'}` : ''}</p>
      {open && (
        <div className="agent-buttons">
          <button className="primary" onClick={() => run(action, 'approve', { hash: action.hash })}>승인</button>
          <button onClick={() => run(action, 'edit', { quantities })}>수량 수정</button>
          <button onClick={() => run(action, 'reject')}>거절</button>
          <button onClick={() => run(action, 'cancel')}>취소</button>
        </div>
      )}
      {open && <small>주문이나 결제는 하지 않아요. 승인하면 이 데모에 목록만 저장됩니다.</small>}
    </div>
  );
}

function Card({ r, decide }) {
  return (
    <article>
      <header><b>{EVENT[r.event.event_type]}</b><span className="agent-badge">{r.action ? ACTION[r.action.status] : STATUS[r.status]}</span></header>
      {r.event.product_id && <p className="agent-sub">{r.event.productName ?? r.event.product_id} {changed(r.event)}</p>}
      {!r.event.product_id && changed(r.event) && <p className="agent-sub">{changed(r.event)}</p>}
      <p>{r.summary}</p>
      {r.reasons.length > 0 && <ul className="agent-reasons">{r.reasons.map((x) => <li key={x}>{x}</li>)}</ul>}
      {r.action && <Proposal key={r.action.hash} action={r.action} run={decide} />}
      {r.toolCalls.length > 0 && (
        <details>
          <summary>어떻게 확인했는지 (도구 {r.toolCalls.length}번, {(r.latencyMs / 1000).toFixed(1)}초)</summary>
          <ol>{r.toolCalls.map((c, i) => <li key={i}>{c.tool} <small>{c.status}</small></li>)}</ol>
          <pre>{JSON.stringify(r.evidence, null, 1)}</pre>
          {r.traceId && <small>LangSmith trace {r.traceId}</small>}
        </details>
      )}
    </article>
  );
}

function Item({ p }) {
  const rate = p.previous ? Math.round(((p.price - p.previous) / p.previous) * 100) : 0;
  const when = p.lapsed ? '한동안 안 사심' : p.due ? '살 때가 됐어요' : p.daysLeft == null ? '주기 확인 중' : `${Math.max(p.daysLeft, 1)}일 뒤 필요`;
  return (
    <li className="shelf-item">
      {p.imageUrl ? <img src={p.imageUrl} alt="" loading="lazy" /> : <span className="shelf-blank" />}
      <div>
        <b>{p.name}</b>
        {(p.essential || p.seasonal) && <span className="shelf-tags">{p.essential && <em>꼭 사기</em>}{p.seasonal && <em>작년 이맘때 구매</em>}</span>}
        <small className={p.due && !p.lapsed ? 'due' : ''}>{when}{p.interval ? ` · ${Math.round(p.interval)}일마다` : ''}</small>
      </div>
      <div className="shelf-price">
        <b>{won(p.price)}</b>
        {!p.available ? <span className="up">품절</span> : p.previous ? <span className={rate > 0 ? 'up' : 'down'}>{rate > 0 ? '▲' : '▼'} {Math.abs(rate)}%</span> : <span>변화 없음</span>}
      </div>
    </li>
  );
}

export default function Agent() {
  const [all, setAll] = useState(false);
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [seen, setSeen] = useState('');
  const load = () => getJson(`/api/agent/state?sessionId=${sessionId}&userId=${userId}`).then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function send(label, url, body) {
    setBusy(label); setError(''); setSeen('');
    try {
      const res = await postJson(url, { sessionId, userId, ...body });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error ?? 'Request failed');
    } catch (e) { setError(e.message); }
    await load(); setBusy('');
  }
  async function check(body) {
    setBusy('watch'); setError('');
    try {
      const res = await postJson('/api/agent/watch', { sessionId, userId, ...body });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error ?? '확인하지 못했어요.');
      setSeen(out.baseline ? `${out.looked}개 상품을 지켜보기 시작했어요. 바뀌면 알려 드릴게요.` : out.silent ? `${out.looked}개 상품을 봤는데 달라진 것이 없어요.` : `${out.changes}건이 바뀌었어요.`);
    } catch (e) { setError(e.message); }
    await load(); setBusy('');
  }
  async function brief() {
    setBusy('brief'); setError('');
    try {
      const res = await postJson('/api/agent/briefing', { sessionId, userId });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(out.error ?? '브리핑을 만들지 못했어요.');
      setSeen(out.briefing ? out.briefing.summary : out.waiting ? '미뤄 둔 제안이 1건이라 그대로 둡니다.' : '미뤄 둔 것이 없어 조용히 있어요.');
    } catch (e) { setError(e.message); }
    await load(); setBusy('');
  }
  const decide = (action, decision, body = {}) => send(decision, `/api/agent/actions/${action.id}/${decision}`, body);

  if (!data) return <main className="agent-page">{error || '불러오는 중…'}</main>;
  const open = data.executions.filter((r) => r.action && ['PENDING', 'EDITED'].includes(r.action.status));
  const answered = data.executions.filter((r) => !open.includes(r) && r.notify !== 'silent');
  const quiet = data.executions.filter((r) => !open.includes(r) && r.notify === 'silent');
  const due = data.shelf.filter((p) => p.due && !p.lapsed).length;
  const moved = data.shelf.filter((p) => p.previous).length;
  return (
    <main className="agent-page">
      <header className="agent-top">
        <div><h1>장보기 지킴이</h1><small>{data.name ?? userId}님 · <a href={`/?user=${userId}`}>대화로 돌아가기</a></small></div>
        <button disabled={!!busy} onClick={() => check({})}>지금 확인</button>
      </header>
      <p className="agent-token">AI 토큰 <b>{data.executions.reduce((n, r) => n + (r.usage?.input ?? 0) + (r.usage?.output ?? 0), 0).toLocaleString()}</b>개 사용 <span>{data.status.ready ? `${data.status.model}${data.status.tracing ? " · 실행 기록 남김" : ""}` : "모델 키 없음"}</span></p>
      <section className="agent-hero">
        <b>{open.length ? `확인할 장바구니가 ${open.length}건 있어요` : '지금은 챙길 것이 없어요'}</b>
        <p>살 이유가 생기면 장바구니를 준비해 둘게요.</p>
        <div className="agent-stats"><span><b>{data.shelf.length}</b>지켜보는 상품</span><span><b>{due}</b>살 때 됨</span><span><b>{moved}</b>값 변동</span></div>
      </section>
      {seen && <p className="agent-note" role="status">{seen}</p>}
      {busy && <p className="agent-note" role="status">확인하는 중…</p>}
      {error && <p className="agent-note" role="alert">{error}</p>}
      {open.map((r) => <Card key={r.executionId} r={r} decide={decide} />)}

      <h2>지켜보는 상품</h2>
      <ul className="shelf">{(all ? data.shelf : data.shelf.slice(0, 5)).map((p) => <Item key={p.productId} p={p} />)}</ul>
      {data.shelf.length > 5 && <button className="agent-wide" onClick={() => setAll(!all)}>{all ? '접기' : `전체 ${data.shelf.length}개 보기`}</button>}

      {answered.length > 0 && <><h2>지난 알림</h2>{answered.map((r) => <Card key={r.executionId} r={r} decide={decide} />)}</>}
      {quiet.length > 0 && (
        <details className="agent-fold"><summary>알리지 않고 넘긴 것 {quiet.length}건</summary>{quiet.map((r) => <Card key={r.executionId} r={r} decide={decide} />)}</details>
      )}
      <details className="agent-fold" open>
        <summary>시연 도구 (상황 만들기)</summary>
        <div className="agent-buttons">
          <button disabled={!!busy} onClick={() => check({ simulate: 'price_rise' })}>값이 오른 상태로 확인</button>
          {data.scenarios.map((s) => <button key={s.id} disabled={!!busy} onClick={() => send(s.id, '/api/agent/replay', { scenario: s.id })}>{s.title}</button>)}
          <button disabled={!!busy} onClick={brief}>묶음 브리핑 만들기</button>
          <button disabled={!!busy} onClick={() => send('reset', '/api/agent/reset', {})}>데모 초기화</button>
        </div>

      </details>
    </main>
  );
}
