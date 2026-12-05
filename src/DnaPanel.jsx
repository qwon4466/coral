import { useEffect, useState } from 'react'

const names = { new: '새로 확인된 내용', duplicate: '기존 자료와 유사', supplement: '기존 설명 보완',
  potential_conflict: '상충 가능성 · 검토 필요', unknown: '판단 보류' }

export default function DnaPanel({ id, request, onRelated }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true, timer
    const load = async () => {
      try {
        const result = await request(`/documents/${id}/dna`)
        if (!active) return
        setData(result)
        if (result.status === 'queued') timer = setTimeout(load, 1800)
      } catch (exc) { if (active) setError(exc.message) }
    }
    setData(null); setError(''); load()
    return () => { active = false; clearTimeout(timer) }
  }, [id, request])
  if (error) return <p className="notice">DNA 분석을 불러오지 못했습니다: {error}</p>
  if (!data || data.status === 'queued') return <p className="notice">문서 본문을 기준으로 DNA 분석을 진행하고 있습니다.</p>
  if (data.status === 'unavailable') return <p className="notice">추출된 본문이 없어 비교할 수 없습니다. 원본을 확인하고 재분석해 주세요.</p>
  const result = data.result || {}
  if (result.status === 'unavailable') return <p className="notice">비교할 수 있는 의미 단위가 없습니다.</p>
  return <div className="dna-panel">
    <p className="analysis-explain">{result.scope}와 비교한 저장 시점의 결과입니다. 수치는 {result.total_units}개 본문 단위를 프로그램이 계산했습니다. 작성 시기와 조건이 다른 내용은 오류로 확정하지 않습니다.</p>
    <div className="dna-metrics"><div><strong>{result.compared_documents}</strong><span>비교 문서</span></div><div><strong>{result.total_units}</strong><span>본문 단위</span></div></div>
    {result.status === 'baseline' ? <p className="notice">기존 비교 문서가 없어 기준 자료로 기록했습니다. 신규 지식 기여율은 계산하지 않았습니다.</p> : <div className="dna-rates">{Object.entries(names).map(([key, label]) => <div key={key}><span>{label}</span><strong>{Math.round((result.rates?.[key] || 0) * 100)}%</strong><small>{result.counts?.[key] || 0}개</small></div>)}</div>}
    {Object.entries(names).map(([key, label]) => {
      const items = result.items?.filter(item => item.kind === key) || []
      return items.length ? <section className="analysis-section" key={key}><small>{label} · {items.length}개</small>{items.slice(0, 20).map((item, index) => <article className="dna-evidence" key={index}><p>{item.text}</p><small>현재 문서: {item.locator}</small><small>{item.reason}</small>{item.source_id && <button className="text-button" onClick={() => onRelated(item.source_id)}>비교 원문 #{item.source_id} · {item.source_locator} 보기 ↗</button>}</article>)}</section> : null
    })}
  </div>
}
