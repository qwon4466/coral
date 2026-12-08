import { useEffect, useRef, useState } from 'react'
import DnaPanel from './DnaPanel.jsx'
import { openShare } from './shareEvent.js'

const statusName = { queued: '분석 대기', processing: '분석 중', ready: '분석 완료', failed: '분석 실패', partial: '일부 추출', unsupported: '원본만 보관', review: '분류 검토 필요', legacy: '기존 분류', confirmed: '사용자 확정' }
const dateText = value => value ? new Date(value).toLocaleDateString('ko-KR') : ''
const sharedAnalysisCache = new Map()
const forgetDocument = id => { for (const key of sharedAnalysisCache.keys()) if (key.startsWith(`${id}:`)) sharedAnalysisCache.delete(key) }

export default function AnalysisPanel({ id, fallback, categories, request, onClose, onRelated, onChanged, notify,
  activeTab, onTabChange, expanded = false, onToggleExpand }) {
  const [analysis, setAnalysis] = useState(null)
  const [localTab, setLocalTab] = useState('summary')
  const [loading, setLoading] = useState(false)
  const [revision, setRevision] = useState(0)
  const [pathDraft, setPathDraft] = useState({ primary: '', secondary: '', tertiary: '' })
  const [aliasDraft, setAliasDraft] = useState('')
  const replacement = useRef(null)
  const version = fallback?.updated_at || ''
  const tab = activeTab || localTab
  const changeTab = value => { setLocalTab(value); onTabChange?.(value) }
  useEffect(() => { if (!activeTab) setLocalTab('summary'); setPathDraft({ primary: '', secondary: '', tertiary: '' }); setAliasDraft('') }, [id])
  useEffect(() => {
    if (!id) return
    let active = true, timer
    const key = `${id}:${version}:${revision}`
    const cached = sharedAnalysisCache.get(key)
    setAnalysis(cached || null)
    setLoading(!cached)
    const load = async () => {
      try {
        const result = await request(`/documents/${id}/analysis`)
        if (!active) return
        setAnalysis(result); setLoading(false)
        if (result.status === 'ready' || result.status === 'failed') {
          sharedAnalysisCache.set(key, result)
          if (sharedAnalysisCache.size > 100) sharedAnalysisCache.delete(sharedAnalysisCache.keys().next().value)
        } else timer = setTimeout(load, 1800)
      } catch (error) { if (active) { setLoading(false); notify(error.message, true) } }
    }
    if (!cached || cached.status === 'queued' || cached.status === 'processing') load()
    return () => { active = false; clearTimeout(timer) }
  }, [id, version, revision, request, notify])
  if (!id) return null

  const doc = analysis?.document || fallback || {}
  const details = analysis?.details || {}
  const path = { primary: doc.category || '기타', secondary: doc.secondary_category || '', tertiary: doc.tertiary_category || '' }
  const draft = pathDraft.primary ? pathDraft : path
  const words = analysis?.words?.top || []
  const maxCount = words[0]?.count || 1
  const related = analysis?.related || []
  const currentStatus = analysis?.status || (loading ? 'queued' : doc.analysis_status || 'queued')
  const pathLabel = [path.primary, path.secondary, path.tertiary].filter(Boolean).join(' / ')
  const invalidate = () => { forgetDocument(id); setAnalysis(null); setRevision(value => value + 1); onChanged() }
  const saveCategory = async () => {
    try {
      await request(`/documents/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ category: draft.primary, secondary_category: draft.secondary, tertiary_category: draft.tertiary }) })
      invalidate(); setPathDraft({ primary: '', secondary: '', tertiary: '' }); notify('분류 경로를 확정했습니다.')
    } catch (error) { notify(error.message, true) }
  }
  const saveAlias = async () => {
    if (!aliasDraft.trim() || !draft.secondary.trim()) return
    try {
      await request('/categories/alias', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ primary_category: draft.primary, name: draft.secondary, alias: aliasDraft.trim() }) })
      setAliasDraft(''); notify('산호초 별칭을 저장했습니다.')
    } catch (error) { notify(error.message, true) }
  }
  const reanalyze = async () => {
    try {
      await request(`/documents/${id}/reanalyze`, { method: 'POST' })
      invalidate(); notify('다시 분석을 시작했습니다.')
    } catch (error) { notify(error.message, true) }
  }
  const replaceOriginal = async event => {
    const file = event.target.files?.[0]
    if (!file) return
    try {
      await request(`/documents/${id}/replace`, { method: 'POST', headers: { 'X-Filename': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' }, body: file })
      invalidate(); notify('원본을 교체했습니다. 새 본문을 분석합니다.')
    } catch (error) { notify(error.message, true) }
    finally { if (replacement.current) replacement.current.value = '' }
  }

  return <div className="analysis-panel">
    <div className="analysis-header">
      <div className="analysis-heading"><span className="eyebrow">CORAL EXPLORER · DOCUMENT</span><div className="analysis-header-actions"><button className="icon-button" aria-label={expanded ? '분석 패널 크기 복원' : '분석 패널 확대'} onClick={onToggleExpand}>{expanded ? '↙' : '⤢'}</button><button className="icon-button" aria-label="분석 패널 닫기" onClick={onClose}>×</button></div></div>
      <h3 title={doc.original_name || doc.title}>{doc.original_name || doc.title || fallback?.label}</h3>
      <div className="analysis-meta"><span>{details.document_type || doc.tertiary_category || doc.mime?.split('/').pop()?.toUpperCase() || '문서'}</span><span>{dateText(doc.created_at)}</span><span className={`status ${currentStatus}`}>{statusName[currentStatus] || currentStatus}</span></div>
      <div className="analysis-path-label" title={pathLabel}>{pathLabel}</div>
      <div className="analysis-links"><a href={`/api/documents/${id}/file`} target="_blank" rel="noreferrer">원본 열기 ↗</a>{doc.source_url && <a href={doc.source_url} target="_blank" rel="noreferrer">원래 웹페이지 ↗</a>}<button onClick={() => openShare([{ id, title: doc.title || doc.original_name }], doc.title || doc.original_name)}>이메일 공유</button><button onClick={() => changeTab('classification')}>카테고리 수정</button></div>
    </div>
    <div className="tabs analysis-tabs" role="tablist" aria-label="문서 분석">
      {[['summary', '요약'], ['words', '단어 빈도수'], ['related', '연관 문서'], ['dna', 'DNA 분석'], ['classification', '분류 관리']].map(([key, label]) => <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'active' : ''} onClick={() => changeTab(key)}>{label}</button>)}
    </div>
    <div className="analysis-content" role="tabpanel">
      {loading && <p className="muted">분석 결과를 불러오는 중입니다…</p>}
      {(currentStatus === 'queued' || currentStatus === 'processing') && <p className="notice">원문 분석 중입니다. 완료되면 이 패널에 자동으로 표시됩니다.</p>}
      {currentStatus === 'failed' && <div className="notice"><strong>분석 실패</strong><p>{analysis?.error || doc.warning || '본문을 읽지 못했습니다.'}</p><button className="secondary small" onClick={reanalyze}>다시 분석</button></div>}
      {tab === 'summary' && <>
        <div className="analysis-section"><small>문서 전체 요약 {details.source === 'local-rules' && <em>· 원문 발췌</em>}</small><p>{analysis?.overview || details.summary || doc.summary || '요약할 본문이 없습니다.'}</p>{details.source === 'local-rules' && <p className="analysis-explain">추출된 본문 여러 구간의 대표 문장을 모았습니다. 생성형 AI 요약은 모델 연결이 필요합니다.</p>}</div>
        {doc.warning && <p className="notice">본문 추출 안내: {doc.warning}</p>}
        <details className="analysis-section"><summary>주요 내용과 원문 위치</summary>{details.highlights?.length ? <ol className="highlight-list">{details.highlights.map((item, index) => <li key={index}><span>{item.text}</span><small>{item.locator || '원문'}</small></li>)}</ol> : <p className="muted">표시할 추출 내용이 없습니다.</p>}</details>
        {doc.tags?.length > 0 && <details className="analysis-section"><summary>핵심 키워드</summary><div className="tag-row">{doc.tags.map(tag => <span className="tag" key={tag}>{tag}</span>)}</div></details>}
        {doc.source_ids?.length > 0 && <div className="analysis-section"><small>병합에 사용한 원본</small><p>{doc.source_ids.map(value => `#${value}`).join(', ')}</p></div>}
      </>}
      {tab === 'words' && <><p className="analysis-explain">추출된 본문에서 직접 계산했습니다. {analysis?.words?.engine === 'kiwipiepy' ? '한국어 형태소 분석 적용' : '기본 단어 분리 적용 · 정확도 향상을 위해 재분석이 필요합니다.'} 조사·불용어를 제외하며 복합명사는 구성 단어와 함께 표시될 수 있습니다.</p>{doc.warning && <p className="notice">본문 추출 안내: {doc.warning}</p>}{analysis?.words?.count_version !== 2 && <p className="notice">이전 분석 결과입니다. 최신 계산 방식으로 확인하려면 <button className="secondary small" onClick={reanalyze}>다시 분석</button>을 눌러 주세요.</p>}<details className="analysis-section"><summary>분석에 사용한 본문 일부 확인</summary>{details.highlights?.length ? details.highlights.map((item, index) => <p key={index}>{item.text} <small>({item.locator || '원문'})</small></p>) : <p>추출된 본문이 없습니다. 원본을 확인해 주세요.</p>}</details><div className="analysis-word-total">분석된 기본 단어 <strong>{(analysis?.words?.total_words || 0).toLocaleString('ko-KR')}</strong>개</div>{words.length ? <><div className="word-bars">{words.slice(0, 10).map((item, index) => <div className="word-row" key={item.word}><span>{index + 1}</span><strong title={item.word}>{item.word}</strong><div><i style={{ width: `${item.count / maxCount * 100}%` }} /></div><b>{item.count}회</b></div>)}</div><div className="analysis-section"><small>주요 키워드 워드클라우드</small><div className="word-cloud" aria-label="주요 단어 워드클라우드">{words.slice(0, 10).map(item => <span key={item.word} style={{ fontSize: `${12 + item.count / maxCount * 20}px` }}>{item.word}</span>)}</div></div></> : <p className="muted">추출된 단어가 없습니다. 원본 텍스트를 확인하고 다시 분석해 보세요.</p>}</>}
      {tab === 'related' && <>{related.length ? <div className="related-list">{related.map(item => <button key={item.id} onClick={() => onRelated(item.id)}><strong>{item.original_name || item.title}</strong><span>{item.category} · {item.topic || '공통 주제'} · {Math.round(item.score * 100)}%</span>{item.common?.length > 0 && <span>공통 키워드: {item.common.join(', ')}</span>}<small>{item.reason}</small></button>)}</div> : <p className="muted">확인된 연관 문서가 없습니다. 공통 키워드나 의미 유사도가 충분한 문서만 표시합니다.</p>}</>}
      {tab === 'dna' && <DnaPanel id={id} request={request} onRelated={onRelated} />}
      {tab === 'classification' && <>
        <div className="classification-path"><span className="eyebrow">자동 분류 경로 · {statusName[doc.classification_status] || '분석 중'}</span><div className="classification-fields"><label>대분류<select value={draft.primary} onChange={event => setPathDraft({ ...draft, primary: event.target.value, secondary: '', tertiary: '' })}>{[...new Set([path.primary, ...categories])].map(value => <option key={value}>{value}</option>)}</select></label><label>과목·프로젝트·활동<input value={draft.secondary} onChange={event => setPathDraft({ ...draft, secondary: event.target.value })} placeholder="본문에서 확인한 이름" /></label><label>세부 주제·문서 유형<input value={draft.tertiary} onChange={event => setPathDraft({ ...draft, tertiary: event.target.value })} placeholder="예: 결과보고서" /></label></div><button className="secondary small" onClick={saveCategory}>분류 확정·저장</button>{doc.classification_status === 'review' && <p className="notice">분류 근거가 부족하거나 모호합니다. 원문을 확인한 뒤 확정해 주세요.</p>}{(details.classification_reason || doc.classification_reason) && <p className="classification-reason">{details.classification_reason || doc.classification_reason}</p>}{(details.evidence || doc.classification_evidence)?.map((item, index) => <p className="classification-evidence" key={index}>“{item.text}” <small>{item.locator}</small></p>)}{draft.secondary && <div className="classification-alias"><input value={aliasDraft} onChange={event => setAliasDraft(event.target.value)} placeholder="같은 산호초의 다른 이름" /><button className="secondary small" onClick={saveAlias} disabled={!aliasDraft.trim()}>별칭 저장</button></div>}</div>
        <div className="classification-extras">{details.document_purpose && <span>작성 목적: {details.document_purpose}</span>}{details.detected_subject && <span>확인한 과목: {details.detected_subject}</span>}{details.detected_project && <span>확인한 프로젝트: {details.detected_project}</span>}{doc.classification_status !== 'confirmed' && doc.classification_confidence > 0 && <span>분류 참고 점수: {Math.round(doc.classification_confidence * 100)}점 · 정확도 보증값 아님</span>}</div>
        <div className="analysis-management-actions"><button className="secondary small" onClick={reanalyze}>문서 재분석</button><button className="secondary small" onClick={() => replacement.current?.click()}>원본 교체</button><input ref={replacement} type="file" hidden onChange={replaceOriginal} /></div>
      </>}
    </div>
  </div>
}
