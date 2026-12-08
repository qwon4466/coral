import { useEffect, useState } from 'react'
import EvolutionPanel from './EvolutionPanel.jsx'
import { openShare } from './shareEvent.js'

const MODES = [
  { id: 'simple', label: '단순 병합', help: '추출된 본문을 순서대로 결합' },
  { id: 'integrated', label: 'AI 통합 병합', help: '중복을 줄이고 주제별로 재구성' },
  { id: 'summary', label: 'AI 요약 병합', help: '핵심 내용만 모아 요약' },
]

export default function MergePanel({ reef, request, onClose, onOpenTab, onOpenDocument, onSaved, onRenamed, notify }) {
  const unique = [...new Map(reef.branches.map(branch => [branch.node.document_id, branch.node])).values()]
  const [selected, setSelected] = useState([])
  const [mode, setMode] = useState('simple')
  const [title, setTitle] = useState(`${reef.node.label} 통합 문서`)
  const [job, setJob] = useState(null)
  const [busy, setBusy] = useState(false)
  const [showEvolution, setShowEvolution] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const [reefName, setReefName] = useState(reef.node.display_label || reef.node.label)
  useEffect(() => { setSelected([]); setJob(null); setTitle(`${reef.node.display_label || reef.node.label} 통합 문서`); setShowEvolution(false); setRenaming(false); setReefName(reef.node.display_label || reef.node.label) }, [reef.node.id, reef.node.display_label])
  useEffect(() => {
    if (!job?.id || !['queued', 'processing'].includes(job.status)) return
    let active = true
    const timer = setTimeout(async () => {
      try { const result = await request(`/merges/${job.id}`); if (active) setJob(result) }
      catch (error) { if (active) notify(error.message, true) }
    }, 1400)
    return () => { active = false; clearTimeout(timer) }
  }, [job, request, notify])
  const toggle = id => setSelected(current => current.includes(id) ? current.filter(item => item !== id) : [...current, id])
  const move = (index, direction) => setSelected(current => {
    const next = [...current], other = index + direction
    if (other < 0 || other >= next.length) return current
    ;[next[index], next[other]] = [next[other], next[index]]
    return next
  })
  const start = async () => {
    if (selected.length < 2) return notify('병합할 문서를 2개 이상 선택해 주세요.', true)
    setBusy(true)
    try {
      const result = await request('/merges', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ category: reef.node.primary_category || reef.node.category || reef.node.label,
          secondary_category: reef.node.primary_category && reef.node.label !== reef.node.primary_category ? reef.node.label : '',
          source_ids: selected, mode, title }) })
      setJob(result)
    } catch (error) { notify(error.message, true) } finally { setBusy(false) }
  }
  const save = async () => {
    setBusy(true)
    try {
      const result = await request(`/merges/${job.id}/save`, { method: 'POST' })
      notify('병합 결과를 새 자료로 저장했습니다.'); onSaved(result.id)
    } catch (error) { notify(error.message, true) } finally { setBusy(false) }
  }
  const renameReef = async event => {
    event.preventDefault()
    if (busy || !reefName.trim()) return
    setBusy(true)
    try {
      await request('/reefs/display-name', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ primary_category: reef.node.primary_category || reef.node.category, secondary_category: reef.node.label, display_name: reefName.trim() }) })
      await onRenamed()
      setRenaming(false); notify('산호초 이름을 변경했습니다.')
    } catch (error) { notify(error.message, true) } finally { setBusy(false) }
  }
  if (showEvolution) return <EvolutionPanel reef={reef} request={request} onOpenDocument={onOpenDocument} notify={notify} onClose={() => setShowEvolution(false)} />
  return <div className="merge-panel"><div className="analysis-heading"><span className="eyebrow">CORAL EXPLORER · REEF</span><button className="icon-button" onClick={onClose} aria-label="산호초 패널 닫기">×</button></div><h3>{reef.node.display_label || reef.node.label} 산호초</h3><p>{reef.node.primary_category || reef.node.category} / {reef.node.display_label || reef.node.label} · 자료 {unique.length}개</p><div className="merge-actions"><button className="secondary small" onClick={() => { setReefName(reef.node.display_label || reef.node.label); setRenaming(true) }}>산호초 이름 수정</button><button className="secondary small" onClick={onOpenTab}>새 탭으로 열기</button><button className="secondary small" onClick={() => openShare(unique.map(node => ({ id: node.document_id, title: node.label })), reef.node.display_label || reef.node.label)}>산호초 이메일 공유</button>{(reef.node.primary_category || reef.node.category) === '작업' && <button className="secondary small" onClick={() => setShowEvolution(true)}>Evolution 발전 과정</button>}</div>
    {renaming && <form className="coral-primary-rename" onSubmit={renameReef}><label>산호초 이름<input autoFocus value={reefName} maxLength={40} onChange={event => setReefName(event.target.value)} required /></label><button className="primary small" disabled={busy || !reefName.trim()}>저장</button><button type="button" className="secondary small" onClick={() => setRenaming(false)}>취소</button><small>이름을 바꿔도 이 산호초의 문서와 자동 분류 연결은 유지됩니다.</small></form>}
    <div className="merge-actions"><button className="secondary small" onClick={() => setSelected(unique.map(node => node.document_id))}>전체 선택</button><button className="secondary small" onClick={() => setSelected([])}>선택 해제</button></div>
    <div className="merge-documents">{unique.map(node => <label key={node.id}><input type="checkbox" checked={selected.includes(node.document_id)} onChange={() => toggle(node.document_id)} /><span>{node.label}</span><small>{node.topics?.[0] || '일반 자료'}</small></label>)}</div>
    {selected.length > 0 && <div className="merge-order"><small>병합 순서</small>{selected.map((id, index) => <div key={id}><span>{index + 1}. {unique.find(node => node.document_id === id)?.label}</span><button disabled={!index} onClick={() => move(index, -1)} aria-label="위로 이동">↑</button><button disabled={index === selected.length - 1} onClick={() => move(index, 1)} aria-label="아래로 이동">↓</button></div>)}</div>}
    <label className="merge-title">결과 문서 이름<input value={title} onChange={event => setTitle(event.target.value)} maxLength={180} /></label>
    <div className="merge-modes">{MODES.map(item => <button key={item.id} className={mode === item.id ? 'active' : ''} onClick={() => setMode(item.id)}><strong>{item.label}</strong><small>{item.help}</small></button>)}</div>
    <button className="primary merge-start" disabled={busy || selected.length < 2 || ['queued', 'processing'].includes(job?.status)} onClick={start}>{busy ? '처리 중…' : '새 문서 만들기'}</button>
    {job && <div className="merge-result"><strong>{job.status === 'ready' ? '병합 완료' : job.status === 'failed' ? '병합 실패' : '병합 진행 중…'}</strong>{job.error && <p className="notice">{job.error}</p>}{job.status === 'ready' && <><pre>{job.result_text}</pre><div className="merge-result-actions"><a className="secondary small" href={`/api/merges/${job.id}/download`} download>Markdown 다운로드 ↗</a><button className="primary small" disabled={busy} onClick={save}>CORAL에 저장</button></div></>}</div>}
  </div>
}
