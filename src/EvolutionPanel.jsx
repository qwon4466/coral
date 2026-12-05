import { useEffect, useState } from 'react'

const json = body => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export default function EvolutionPanel({ reef, request, onOpenDocument, notify, onClose }) {
  const category = reef.node.primary_category || reef.node.category
  const secondary = reef.node.label
  const [timeline, setTimeline] = useState(null)
  const [error, setError] = useState('')
  const [point, setPoint] = useState(null)
  const [pair, setPair] = useState([])
  const [comparison, setComparison] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { let active = true
    request(`/reefs/evolution?category=${encodeURIComponent(category)}&secondary=${encodeURIComponent(secondary)}`)
      .then(value => { if (active) { setTimeline(value); setPoint(value.total); setError('') } })
      .catch(exc => { if (active) setError(exc.message) })
    return () => { active = false }
  }, [category, secondary, request])
  const reorder = async (index, direction) => {
    const ids = timeline.documents.map(item => item.id)
    ;[ids[index], ids[index + direction]] = [ids[index + direction], ids[index]]
    setBusy(true)
    try { const value = await request('/reefs/evolution/order', json({ category, secondary, document_ids: ids })); setTimeline(value); setComparison(null) }
    catch (exc) { notify(exc.message, true) } finally { setBusy(false) }
  }
  const compare = async () => {
    if (pair.length !== 2) return
    setBusy(true)
    try { setComparison(await request('/reefs/evolution/compare', json({ category, secondary, first_id: pair[0], second_id: pair[1] }))) }
    catch (exc) { notify(exc.message, true) } finally { setBusy(false) }
  }
  const toggle = id => setPair(previous => previous.includes(id) ? previous.filter(value => value !== id) : [...previous.slice(-1), id])
  if (error) return <div className="notice">{error}<button onClick={onClose}>뒤로</button></div>
  if (!timeline) return <p className="muted">프로젝트 발전 과정을 불러오는 중입니다…</p>
  const visible = timeline.documents.slice(0, point ?? timeline.total)
  return <div className="evolution-panel"><div className="analysis-heading"><span className="eyebrow">CORAL EVOLUTION</span><button className="secondary small" onClick={onClose}>병합 화면으로</button></div>
    <h3>{secondary} 발전 과정</h3><p className="analysis-explain">{timeline.note}</p>
    <label className="evolution-slider">시점별 산호 성장 · {visible.length}/{timeline.total}개 자료<input type="range" min="0" max={timeline.total} value={point ?? timeline.total} onChange={event => setPoint(Number(event.target.value))} /></label>
    <div className="evolution-mini-reef" aria-label={`해당 시점까지 ${visible.length}개 문서 가지`}><span>🪸</span>{visible.map(item => <i key={item.id} title={item.title} />)}</div>
    <p className="analysis-explain">문서 2개를 순서대로 선택해 상세 비교할 수 있습니다.</p><button className="secondary small" disabled={pair.length !== 2 || busy} onClick={compare}>선택 문서 비교</button>
    <div className="evolution-timeline">{visible.map((item, index) => <article key={item.id}><div className="evolution-step">{index + 1}</div><div className="evolution-card"><strong>{item.title}</strong><small>{item.stage} · {item.internal_date || '작성일 미확인'}{item.version ? ` · v${item.version}` : ''}</small>{item.order_review_needed && <small>순서 검토 필요 · 업로드 {item.upload_date?.slice(0, 10)}</small>}
      <div className="evolution-actions"><button onClick={() => onOpenDocument(item.id)}>원문 보기</button><label><input type="checkbox" checked={pair.includes(item.id)} onChange={() => toggle(item.id)} />비교 선택</label><button disabled={busy || index === 0} onClick={() => reorder(index, -1)}>↑</button><button disabled={busy || index === timeline.total - 1} onClick={() => reorder(index, 1)}>↓</button></div>
      {item.compared_with && <div className="evolution-changes">{[['new', '추가 확인'], ['supplement', '보완'], ['potential_conflict', '상충 가능']].map(([key, label]) => item.changes?.[key]?.length ? <details key={key}><summary>{label} {item.changes[key].length}개</summary>{item.changes[key].map((part, i) => <p key={i}>{part.text}<small>{part.locator} · 이전 문서 #{part.source_id} {part.source_locator}</small></p>)}</details> : null)}{item.explicit_removals?.length > 0 && <details><summary>명시된 제거 표현 {item.explicit_removals.length}개 · 확인 필요</summary>{item.explicit_removals.map((part, i) => <p key={i}>{part.text}<small>{part.locator}</small></p>)}</details>}</div>}
    </div></article>)}</div>
    {comparison && <section className="analysis-section"><small>선택 문서 비교 · {comparison.first.title} → {comparison.second.title}</small>{comparison.comparison.items?.filter(item => item.kind !== 'duplicate').slice(0, 20).map((item, i) => <p key={i}>{item.text} <small>{item.locator} · {item.reason}</small></p>)}</section>}
  </div>
}
