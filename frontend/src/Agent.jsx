import React, { useEffect, useState } from 'react';
import { getJson, postJson, won, sessionId } from './api.js';

const userId = new URLSearchParams(location.search).get('user') ?? 'hyewon';
const STATUS = { ANALYZING: '분석 중', AWAITING_APPROVAL: '승인 대기', RECOMMENDED: '추천 준비됨', NO_ACTION: '개입 안 함', SUPPRESSED: '중복이라 조용히', FAILED: '실패', CORRECTED: '정정' };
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

export default function Agent() {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [seen, setSeen] = useState('');
  const load = () => getJson(`/api/agent/state?sessionId=${sessionId}&userId=${userId}`).then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function send(label, url, body) {
    setBusy(label); setError('');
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
      setSeen(out.baseline ? `처음 확인: ${out.looked}개 상품을 장부에 적었고 아무 말도 하지 않아요.` : out.silent ? `${out.looked}개 상품을 확인했고 새 정보가 없어 조용히 있어요.` : `${out.changes}건이 바뀌었어요.`);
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
  return (
    <main className="agent-page">
      <h1>HistoryCart Agent</h1>
      <p>새로 바뀐 것이 있을 때만 말을 걸고, 다음에 할 일을 준비해 둡니다. 결정은 직접 하세요.</p>
      <p><small>데모 계정 {userId} · {data.status.model}{data.status.ready ? '' : ' · 모델 키 없음'} · LangSmith {data.status.tracing ? '켜짐' : '꺼짐'} · <a href={`/?user=${userId}`}>대화로</a></small></p>
      <h2>지금 확인</h2>
      <div className="agent-buttons">
        <button disabled={!!busy} onClick={() => check({})}>변화 확인</button>
        <button disabled={!!busy} onClick={() => check({ simulate: 'price_rise' })}>값이 오른 상태로 확인</button>
      </div>
      {seen && <p role="status">{seen}</p>}
      <div className="agent-buttons"><button disabled={!!busy} onClick={brief}>묶음 브리핑 만들기</button></div>
      <h2>사건 재생</h2>
      <div className="agent-buttons">
        {data.scenarios.map((s) => <button key={s.id} disabled={!!busy} onClick={() => send(s.id, '/api/agent/replay', { scenario: s.id })}>{s.title}</button>)}
        <button disabled={!!busy} onClick={() => send('reset', '/api/agent/reset', {})}>데모 초기화</button>
      </div>
      {busy && <p role="status">분석 중…</p>}
      {error && <p role="alert">{error}</p>}
      <h2>에이전트가 한 일</h2>
      {data.executions.length === 0 && <p>아직 없어요. 위에서 확인하거나 사건을 보내 보세요.</p>}
      {data.executions.map((r) => (
        <article key={r.executionId}>
          <header><b>{EVENT[r.event.event_type]}</b> <span className="agent-badge">{r.action ? ACTION[r.action.status] : STATUS[r.status]}</span><span className="agent-badge">{NOTIFY[r.notify]}</span></header>
          <p><small>{r.event.product_id ? (r.event.productName ?? r.items[0]?.name ?? r.evidence.find((e) => e.source === 'current_price')?.data.name ?? r.event.product_id) : ''} {changed(r.event)}</small></p>
          <p>{r.summary}</p>
          {r.reasons.length > 0 && <ul>{r.reasons.map((x) => <li key={x}>{x}</li>)}</ul>}
          {r.action && <Proposal key={r.action.hash} action={r.action} run={decide} />}
          {r.toolCalls.length > 0 && (
            <details>
              <summary>근거와 실행 단계 (도구 {r.toolCalls.length}번, {(r.latencyMs / 1000).toFixed(1)}초)</summary>
              <ol>{r.toolCalls.map((c, i) => <li key={i}>{c.tool} <small>{c.status}</small></li>)}</ol>
              <pre>{JSON.stringify(r.evidence, null, 1)}</pre>
            </details>
          )}
          {r.traceId && <p><small>LangSmith trace {r.traceId}</small></p>}
        </article>
      ))}
    </main>
  );
}
