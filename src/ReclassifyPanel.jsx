import { useEffect, useState } from 'react'

const label = path => [path?.primary_category, path?.secondary_category, path?.tertiary_category].filter(Boolean).join(' / ')

export default function ReclassifyPanel({ documents, request, onChanged, notify }) {
  const [selected, setSelected] = useState([])
  const [batch, setBatch] = useState(null)
  const [applyIds, setApplyIds] = useState([])
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!batch?.id || !['queued', 'processing'].includes(batch.status)) return
    let active = true
    const timer = setTimeout(async () => {
      try {
        const result = await request(`/reclassifications/${batch.id}`)
        if (active) {
          setBatch(result)
          if (result.status === 'ready') setApplyIds(result.preview.filter(item => item.changed && !item.manual && !item.proposed.review_required).map(item => item.id))
        }
      } catch (error) { if (active) notify(error.message, true) }
    }, 900)
    return () => { active = false; clearTimeout(timer) }
  }, [batch, request, notify])
  const start = async all => {
    if (!all && !selected.length) return notify('미리볼 자료를 선택해 주세요.', true)
    setBusy(true); setBatch(null)
    try {
      const result = await request('/reclassifications/preview', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source_ids: all ? null : selected }) })
      setBatch(result)
    } catch (error) { notify(error.message, true) } finally { setBusy(false) }
  }
  const apply = async () => {
    if (!applyIds.length) return
    setBusy(true)
    try {
      const result = await request(`/reclassifications/${batch.id}/apply`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source_ids: applyIds }) })
      setBatch(current => ({ ...current, status: 'applied', applied: result }))
      onChanged(); notify(`${result.applied.length}개 문서의 분류를 적용했습니다.`)
    } catch (error) { notify(error.message, true) } finally { setBusy(false) }
  }
  return <section className="setting-card wide reclassify-panel"><div className="setting-icon green">↻</div><h2>기존 자료 재분류</h2><p>원본과 문서 ID를 유지하며 본문 기준 새 경로를 미리 봅니다. 수동 확정된 경로는 적용 대상에서 제외됩니다.</p>
    <div className="reclassify-actions"><button className="secondary small" onClick={() => setSelected(documents.map(item => item.id))}>최근 자료 전체 선택</button><button className="secondary small" onClick={() => setSelected([])}>선택 해제</button><button className="secondary small" disabled={busy || !selected.length} onClick={() => start(false)}>선택 자료 미리보기</button><button className="primary small" disabled={busy} onClick={() => start(true)}>저장된 전체 자료 미리보기</button></div>
    <div className="reclassify-documents">{documents.map(doc => <label key={doc.id}><input type="checkbox" checked={selected.includes(doc.id)} onChange={event => setSelected(current => event.target.checked ? [...current, doc.id] : current.filter(id => id !== doc.id))} /><span>{doc.title}</span><small>{doc.category}{doc.secondary_category ? ` / ${doc.secondary_category}` : ''}</small></label>)}</div>
    {batch && <div className="reclassify-result"><strong>{batch.status === 'queued' || batch.status === 'processing' ? `본문 분류 중 · ${batch.progress || 0}/${batch.total}` : batch.status === 'failed' ? '미리보기 실패' : batch.status === 'applied' ? '재분류 적용 완료' : '재분류 미리보기'}</strong>{batch.error && <p className="notice">{batch.error}</p>}{batch.preview?.map(item => <label className="reclassify-row" key={item.id}><input type="checkbox" disabled={item.manual || !item.changed || batch.status === 'applied'} checked={applyIds.includes(item.id)} onChange={event => setApplyIds(current => event.target.checked ? [...current, item.id] : current.filter(id => id !== item.id))} /><span><b>{item.title}</b><small>현재: {label(item.current) || '기존 분류'}</small><small>제안: {label(item.proposed)} {item.proposed.review_required ? '· 검토 필요' : ''}</small><small>{item.manual ? '사용자 확정 분류 유지' : item.proposed.classification_reason}</small></span></label>)}{batch.status === 'ready' && <button className="primary small" disabled={busy || !applyIds.length} onClick={apply}>선택한 {applyIds.length}개 분류 적용</button>}{batch.applied && <p>적용 {batch.applied.applied.length}개 · 보류 {batch.applied.skipped.length}개</p>}</div>}
  </section>
}
