import { useState } from 'react'
import { openShare } from './shareEvent.js'

export default function ComparePanel({ graph, initialReefId = '', available, request, notify }) {
  const reefs = (graph.nodes || []).filter(node => node.type === 'topic')
  const [reefId, setReefId] = useState(initialReefId)
  const [titles, setTitles] = useState(true)
  const [keywords, setKeywords] = useState(true)
  const [peer, setPeer] = useState(null)
  const [result, setResult] = useState(null)
  const [selected, setSelected] = useState([])
  const [busy, setBusy] = useState(false)
  const reef = reefs.find(item => item.id === reefId) || reefs[0]
  const category = reef?.primary_category || reef?.category || ''
  const secondary = reef?.label || ''
  const exportManifest = async () => { setBusy(true)
    try {
      const value = await request(`/reef-compare/manifest?category=${encodeURIComponent(category)}&secondary=${encodeURIComponent(secondary)}&titles=${titles ? 1 : 0}&keywords=${keywords ? 1 : 0}`)
      const blob = new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob), link = document.createElement('a')
      link.href = url; link.download = `CORAL_${secondary.replace(/[\\/:*?"<>|]/g, '_')}_비교목록.json`; link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
      notify('선택한 산호초의 비교 목록을 내려받았습니다. 전달할 사람을 직접 선택해 주세요.')
    } catch (exc) { notify(exc.message, true) } finally { setBusy(false) } }
  const readPeer = async file => {
    if (!file) return
    if (file.size > 900000) return notify('비교 목록은 900KB 이하이어야 합니다.', true)
    try { const value = JSON.parse(await file.text()); if (value.format !== 'coral-reef-manifest-v1') throw new Error('CORAL 비교 목록 파일이 아닙니다.'); setPeer(value); setResult(null) }
    catch (exc) { notify(exc.message, true) }
  }
  const compare = async () => { setBusy(true)
    try { const value = await request('/reef-compare', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ category, secondary, peer_manifest: peer }) }); setResult(value); setSelected(value.mine_only.map(item => item.id)) }
    catch (exc) { notify(exc.message, true) } finally { setBusy(false) } }
  const toggle = id => setSelected(current => current.includes(id) ? current.filter(value => value !== id) : [...current, id])
  const shareable = result ? [...result.mine_only.map(item => ({ id: item.id, title: item.title })),
    ...result.similar.map(item => ({ id: item.mine, title: item.mine_title }))] : []
  return <div className="compare-panel"><div className="page-heading"><span className="eyebrow">REEF COMPARE</span><h1>산호초 비교</h1><p>상대방이 직접 내보낸 비교 목록과 내 산호초를 대조합니다. 원본 자료는 비교 목록에 포함되지 않습니다.</p></div>
    {!available ? <div className="notice">현재 공개 주소는 로그인 없이 열려 있어 사용자 간 비교가 잠겨 있습니다. 소유자 전용 Cloudflare Access 설정 후 사용할 수 있습니다.</div> : <>
      <section className="setting-card"><h2>내 산호초 선택</h2><select value={reef?.id || ''} onChange={event => { setReefId(event.target.value); setResult(null); setSelected([]) }}>{reefs.map(item => <option value={item.id} key={item.id}>{item.primary_category} / {item.label} · {item.count}개 자료</option>)}</select>
        <p>내가 상대방에게 공개할 비교 정보</p><label><input type="checkbox" checked={titles} onChange={event => setTitles(event.target.checked)} /> 문서 제목·유형</label><label><input type="checkbox" checked={keywords} onChange={event => setKeywords(event.target.checked)} /> 주요 키워드</label><p className="analysis-explain">원본·본문은 제외합니다. 파일 및 본문 해시와 문단 지문은 동일·유사 자료를 찾기 위해 포함됩니다.</p><button className="secondary" disabled={!reef || busy} onClick={exportManifest}>이 산호초의 비교 목록 내보내기</button></section>
      <section className="setting-card"><h2>상대방 비교 목록</h2><p>상대방이 자신의 CORAL에서 같은 과정을 거쳐 만든 JSON 파일을 직접 전달받아 선택하세요.</p><input type="file" accept="application/json,.json" onChange={event => readPeer(event.target.files?.[0])} />{peer && <p>{peer.reef?.category} / {peer.reef?.secondary} · {peer.documents?.length || 0}개 자료</p>}<button className="primary" disabled={!reef || !peer || busy} onClick={compare}>선택한 두 산호초 비교</button></section>
      {result && <section className="compare-result"><div className="compare-head"><div><strong>내 산호초</strong><span>{result.mine.category} / {result.mine.secondary}</span><b>{result.mine.count}개</b></div><span className="compare-fish" aria-hidden="true">🐟</span><div><strong>상대 산호초</strong><span>{result.peer.category} / {result.peer.secondary}</span><b>{result.peer.count}개</b></div></div><p className="analysis-explain">{result.note}</p><div className="compare-counts"><span>완전 동일 {result.common.length}</span><span>유사·검토 필요 {result.similar.length}</span><span>나만 보유 {result.mine_only.length}</span><span>상대만 보유 {result.peer_only.length}</span></div>
        <div className="compare-lists"><section><h3>공통 자료</h3>{result.common.map((item, i) => <p key={i}>{item.mine_title} ↔ {item.peer_title}<small>{item.reason}</small></p>)}</section><section><h3>유사 자료 · 원문 확인 필요</h3>{result.similar.map((item, i) => <label className="compare-pick" key={i}><input type="checkbox" checked={selected.includes(item.mine)} onChange={() => toggle(item.mine)} /><span>{item.mine_title} ↔ {item.peer_title}<small>{item.reason} · {Math.round(item.score * 100)}%</small></span></label>)}</section><section><h3>나만 보유한 자료</h3>{result.mine_only.map(item => <label className="compare-pick" key={item.id}><input type="checkbox" checked={selected.includes(item.id)} onChange={() => toggle(item.id)} />{item.title}</label>)}</section><section><h3>상대방만 보유한 자료</h3>{result.peer_only.map((item, i) => <p key={i}>{item.title}</p>)}</section></div>
        {shareable.length > 0 && <div className="compare-share"><button className="secondary small" onClick={() => setSelected(shareable.map(item => item.id))}>공유 가능 자료 전체 선택</button><button className="secondary small" onClick={() => setSelected(result.mine_only.map(item => item.id))}>나만 보유한 자료만</button><button className="secondary small" onClick={() => setSelected([])}>선택 해제</button><button className="primary small" disabled={!selected.length} onClick={() => openShare(shareable.filter(item => selected.includes(item.id)).map(item => ({ id: Number(item.id), title: item.title })), secondary)}>{selected.length}개 자료 이메일 공유</button></div>}
      </section>}
    </>}
  </div>
}
