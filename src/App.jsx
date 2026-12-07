import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import ReclassifyPanel from './ReclassifyPanel.jsx'
import MailSettings from './MailSettings.jsx'
import ShareModal from './ShareModal.jsx'
import { openShare } from './shareEvent.js'

const CoralMap = lazy(() => import('./Map.jsx'))

async function request(path, options = {}) {
  const response = await fetch(`/api${path}`, options)
  const kind = response.headers.get('content-type') || ''
  const payload = kind.includes('json') ? await response.json() : await response.text()
  if (!response.ok) throw new Error(payload.error || `요청 실패 (${response.status})`)
  return payload
}
const json = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
const statusLabel = { queued: '분석 대기', processing: '분석 중', ready: '검색 가능', partial: '일부 검색 가능', unsupported: '원본만 보관', failed: '처리 실패' }
const dateText = value => value ? new Date(value).toLocaleDateString('ko-KR', { year: 'numeric', month: 'short', day: 'numeric' }) : ''
const BUBBLES = Array.from({ length: 18 }, (_, index) => ({
  left: `${(index * 37 + 11) % 98}%`, size: `${5 + index % 5 * 3}px`,
  duration: `${11 + index % 6 * 2}s`, delay: `${-(index * 2.3) % 22}s`, drift: `${(index % 2 ? 1 : -1) * (20 + index % 4 * 12)}px`,
}))
const iconFor = name => {
  const ext = (name || '').split('.').pop().toLowerCase()
  if (['png', 'jpg', 'jpeg', 'webp', 'bmp', 'tiff'].includes(ext)) return '▧'
  if (['pdf'].includes(ext)) return '▤'
  if (['xlsx', 'xlsm', 'csv', 'tsv'].includes(ext)) return '▦'
  if (['html', 'htm'].includes(ext)) return '↗'
  return '▣'
}

function Icon({ name, size = 20 }) {
  const common = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true }
  const paths = {
    home: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
    search: <><circle cx="11" cy="11" r="7" /><path d="m16 16 5 5" /></>,
    folder: <path d="M3 6a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />,
    map: <><path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3z" /><path d="M9 3v15M15 6v15" /></>,
    mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m3 7 9 7 9-7" /></>,
    settings: <><circle cx="12" cy="12" r="3" /><path d="M12 2v2m0 16v2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M2 12h2m16 0h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>,
    upload: <><path d="M12 16V3m0 0L7 8m5-5 5 5" /><path d="M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" /></>,
    arrow: <><path d="M5 12h14m-7-7 7 7-7 7" /></>,
    close: <path d="M5 5l14 14M19 5 5 19" />,
    spark: <><path d="m12 2 1.8 6.2L20 10l-6.2 1.8L12 18l-1.8-6.2L4 10l6.2-1.8z" /><path d="m19 17 .5 2 2 .5-2 .5-.5 2-.5-2-2-.5 2-.5z" /></>,
    link: <><path d="M10 13a5 5 0 0 0 7 .2l3-3a5 5 0 0 0-7-7l-2 2" /><path d="M14 11a5 5 0 0 0-7-.2l-3 3a5 5 0 0 0 7 7l2-2" /></>,
  }
  return <svg {...common}>{paths[name]}</svg>
}

function FileCard({ doc, onOpen, compact = false }) {
  return <button className={`file-card ${compact ? 'compact' : ''}`} onClick={() => onOpen(doc.id)}>
    <span className={`file-icon ${doc.source_type === 'url' ? 'link' : ''}`}>{iconFor(doc.original_name)}</span>
    <span className="file-card-main"><strong title={doc.title}>{doc.title}</strong><small>{doc.summary || doc.warning || '분석을 기다리고 있습니다.'}</small><span className="file-meta"><span className={`status ${doc.status}`}>{statusLabel[doc.status] || doc.status}</span><span>{dateText(doc.created_at)}</span><em className="category-chip">{doc.category}{doc.secondary_category ? ` / ${doc.secondary_category}` : ''}</em>{doc.tags?.slice(0, 1).map(tag => <em key={tag}>{tag}</em>)}</span></span>
    <span className="file-arrow">↗</span>
  </button>
}

function UploadModal({ onClose, onCreated, notify }) {
  const [tab, setTab] = useState('file')
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const input = useRef(null)
  const uploadFiles = async files => {
    if (!files?.length) return
    setBusy(true)
    let added = 0, duplicate = 0
    try {
      for (const file of files) {
        const result = await request('/files', { method: 'POST', headers: { 'X-Filename': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' }, body: file })
        result.duplicate ? duplicate++ : added++
      }
      notify(`${added}개 자료를 저장했습니다${duplicate ? ` · 중복 ${duplicate}개` : ''}`)
      onCreated()
      onClose()
    } catch (error) { notify(error.message, true) } finally { setBusy(false) }
  }
  const submit = async event => {
    event.preventDefault(); setBusy(true)
    try {
      if (tab === 'link') await request('/url', json('POST', { url }))
      else await request('/text', json('POST', { title, content }))
      notify('자료를 저장했습니다. 분석을 시작합니다.'); onCreated(); onClose()
    } catch (error) { notify(error.message, true) } finally { setBusy(false) }
  }
  return <div className="modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose() }}><div className="upload-modal" role="dialog" aria-modal="true" aria-label="새 자료 저장"><div className="modal-heading"><div><span className="eyebrow">ADD TO YOUR MEMORY</span><h2>새 자료 저장</h2><p>일단 넣어두세요. 정리는 Coral이 할게요.</p></div><button className="icon-button" onClick={onClose} aria-label="닫기"><Icon name="close" /></button></div><div className="tabs"><button className={tab === 'file' ? 'active' : ''} onClick={() => setTab('file')}>파일</button><button className={tab === 'link' ? 'active' : ''} onClick={() => setTab('link')}>URL 링크</button><button className={tab === 'text' ? 'active' : ''} onClick={() => setTab('text')}>텍스트 메모</button></div>
    {tab === 'file' ? <div className="modal-drop" onDragOver={event => event.preventDefault()} onDrop={event => { event.preventDefault(); uploadFiles(Array.from(event.dataTransfer.files)) }} onClick={() => input.current?.click()}><div className="drop-illustration"><Icon name="upload" size={32} /></div><strong>파일을 이곳에 놓으세요</strong><p>또는 클릭해서 여러 파일을 선택하세요</p><small>PDF · Word · Excel · 한글 · 이미지 · 텍스트 등 모든 원본을 보관합니다</small><input ref={input} type="file" multiple hidden onChange={event => uploadFiles(Array.from(event.target.files))} /></div> : <form onSubmit={submit} className="upload-form">{tab === 'link' ? <><label>웹 주소</label><input type="url" value={url} onChange={event => setUrl(event.target.value)} placeholder="https://example.com/interesting-article" required /><p>공개 페이지는 본문을 추출합니다. 접근이 제한되면 링크 자체를 보관합니다.</p></> : <><label>제목</label><input value={title} onChange={event => setTitle(event.target.value)} placeholder="이 메모를 기억할 이름" required /><label>내용</label><textarea value={content} onChange={event => setContent(event.target.value)} placeholder="생각나는 대로 붙여넣거나 입력하세요" required rows={8} /></>}<button disabled={busy} className="primary submit" type="submit">{busy ? '저장 중…' : '저장하고 정리하기'} <Icon name="arrow" size={17} /></button></form>}
    {busy && tab === 'file' && <p className="upload-busy">파일을 저장하고 있습니다…</p>}</div></div>
}

function Detail({ id, onClose, onChanged, onShowMap, notify }) {
  const [doc, setDoc] = useState(null)
  const [tab, setTab] = useState('summary')
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState({ title: '', summary: '', tags: '' })
  useEffect(() => { let current = true; request(`/documents/${id}`).then(data => { if (current) { setDoc(data); setDraft({ title: data.title, summary: data.summary, tags: data.tags.join(', ') }) } }).catch(error => notify(error.message, true)); return () => { current = false } }, [id])
  const save = async () => {
    try { const updated = await request(`/documents/${id}`, json('PATCH', { title: draft.title, summary: draft.summary, tags: draft.tags.split(',').map(tag => tag.trim()).filter(Boolean) })); setDoc(updated); setEditing(false); onChanged(); notify('변경 내용을 저장했습니다.') } catch (error) { notify(error.message, true) }
  }
  const remove = async () => {
    if (!window.confirm('이 자료를 보관함에서 삭제할까요?')) return
    try { await request(`/documents/${id}`, { method: 'DELETE' }); onChanged(); onClose(); notify('자료를 삭제했습니다.') } catch (error) { notify(error.message, true) }
  }
  if (!doc) return <div className="detail-backdrop" onClick={onClose}><aside className="detail-drawer" onClick={event => event.stopPropagation()}>불러오는 중…</aside></div>
  const previewable = doc.mime === 'application/pdf' || doc.mime?.startsWith('image/') || doc.mime === 'text/html'
  return <div className="detail-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose() }}><aside className="detail-drawer" role="dialog" aria-modal="true" aria-label="자료 상세"><div className="detail-top"><span className="eyebrow">SAVED MATERIAL</span><button className="icon-button" onClick={onClose} aria-label="닫기"><Icon name="close" /></button></div><div className="detail-body"><div className="detail-docicon">{iconFor(doc.original_name)}</div>{editing ? <input className="detail-title-input" value={draft.title} onChange={event => setDraft({ ...draft, title: event.target.value })} /> : <h2>{doc.title}</h2>}<div className="detail-meta"><span className={`status ${doc.status}`}>{statusLabel[doc.status]}</span><span>{dateText(doc.created_at)}</span><span>{doc.original_name}</span></div>{doc.warning && <div className="notice">{doc.warning}</div>}<div className="detail-actions"><a href={`/api/documents/${id}/file`} target="_blank" rel="noreferrer" className="primary small">원본 열기 ↗</a>{doc.source_url && <a href={doc.source_url} target="_blank" rel="noreferrer" className="secondary small">원래 웹페이지 ↗</a>}<button className="secondary small" onClick={() => { setEditing(!editing); setTab('summary') }}>{editing ? '취소' : '편집'}</button><button className="secondary small" onClick={() => openShare([{ id, title: doc.title }], doc.title)}>이메일 공유</button><button className="secondary small" onClick={() => onShowMap(id)}>지도에서 보기</button></div><div className="tabs detail-tabs"><button className={tab === 'summary' ? 'active' : ''} onClick={() => setTab('summary')}>요약 · 정보</button><button className={tab === 'original' ? 'active' : ''} onClick={() => setTab('original')}>원문 내용</button><button className={tab === 'history' ? 'active' : ''} onClick={() => setTab('history')}>변경 이력</button></div>
    {tab === 'summary' && <section className="detail-section"><div className="section-label"><Icon name="spark" size={17} /> 자동 요약</div>{editing ? <textarea rows={7} value={draft.summary} onChange={event => setDraft({ ...draft, summary: event.target.value })} /> : <p>{doc.summary || '아직 요약할 내용이 없습니다.'}</p>}<div className="section-label">주제 태그</div>{editing ? <input value={draft.tags} onChange={event => setDraft({ ...draft, tags: event.target.value })} placeholder="쉼표로 구분" /> : <div className="tag-row">{doc.tags.map(tag => <span className="tag" key={tag}>{tag}</span>)}</div>}{editing && <button className="primary" onClick={save}>변경 저장</button>}</section>}
    {tab === 'original' && <section className="detail-section">{previewable ? <div className="original-preview">{doc.mime.startsWith('image/') ? <img src={`/api/documents/${id}/file`} alt={doc.title} /> : <iframe src={`/api/documents/${id}/file`} title={doc.title} sandbox="allow-same-origin" />}</div> : null}<div className="section-label">추출된 내용과 원문 위치</div>{doc.units?.length ? doc.units.map((unit, i) => <div className="source-unit" key={i}><small>{unit.locator || `내용 ${i + 1}`}</small><p>{unit.text}</p></div>) : <p className="muted">추출된 텍스트가 없습니다. 원본 파일은 위 버튼으로 열 수 있습니다.</p>}</section>}
    {tab === 'history' && <section className="detail-section"><p className="muted">사용자가 수정한 이전 버전을 복원할 수 있습니다.</p>{doc.revisions?.length ? doc.revisions.map(item => <div className="revision" key={item.id}><span>버전 {item.version} · {dateText(item.created_at)}</span><button onClick={async () => { try { const updated = await request(`/documents/${id}/restore`, json('POST', { revision_id: item.id })); setDoc(updated); onChanged(); notify('이전 버전을 복원했습니다.') } catch (error) { notify(error.message, true) } }}>복원</button></div>) : <p>아직 수정 이력이 없습니다.</p>}</section>}
    </div><div className="detail-bottom"><button className="text-button" onClick={async () => { try { await request(`/documents/${id}/reanalyze`, { method: 'POST' }); notify('다시 분석을 시작했습니다.'); onChanged(); onClose() } catch (error) { notify(error.message, true) } }}>↻ 다시 분석</button><button className="danger-link" onClick={remove}>자료 삭제</button></div></aside></div>
}

export default function App() {
  const [page, setPage] = useState('home')
  const [stats, setStats] = useState({ total: 0, ready: 0, active_jobs: 0, topics: 0, top_tags: [] })
  const [docs, setDocs] = useState([])
  const [graph, setGraph] = useState({ nodes: [], edges: [], total_documents: 0, shown_documents: 0 })
  const [jobs, setJobs] = useState([])
  const [settings, setSettings] = useState(null)
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [searched, setSearched] = useState(false)
  const [asking, setAsking] = useState(false)
  const [answer, setAnswer] = useState(null)
  const [upload, setUpload] = useState(false)
  const [detailId, setDetailId] = useState(null)
  const [selectedDocumentId, setSelectedDocumentId] = useState(null)
  const [filterTag, setFilterTag] = useState('')
  const [libraryView, setLibraryView] = useState('reef')
  const [focusId, setFocusId] = useState('')
  const [toast, setToast] = useState(null)
  const [share, setShare] = useState(null)
  const [online, setOnline] = useState(true)
  const [backgroundAnimation, setBackgroundAnimation] = useState(() => {
    try { return localStorage.getItem('coral.background-animation.v1') !== 'off' } catch { return true }
  })
  const [pageVisible, setPageVisible] = useState(() => !document.hidden)
  const timer = useRef(null)
  const lastSearch = useRef('')
  const searchRequest = useRef(0)
  useEffect(() => {
    const visibility = () => setPageVisible(!document.hidden)
    document.addEventListener('visibilitychange', visibility)
    return () => document.removeEventListener('visibilitychange', visibility)
  }, [])
  useEffect(() => { try { localStorage.setItem('coral.background-animation.v1', backgroundAnimation ? 'on' : 'off') } catch { /* Storage may be disabled. */ } }, [backgroundAnimation])
  useEffect(() => { const receive = event => setShare(event.detail); window.addEventListener('coral:share', receive); return () => window.removeEventListener('coral:share', receive) }, [])
  const notify = useCallback((message, error = false) => { setToast({ message, error }); clearTimeout(timer.current); timer.current = setTimeout(() => setToast(null), 5000) }, [])
  const refresh = useCallback(async () => {
    try {
      const [s, d, g, j, config] = await Promise.all([request('/stats'), request('/documents?limit=100'), request('/graph'), request('/jobs'), request('/settings')])
      setStats(s); setDocs(d.documents); setGraph(previous => JSON.stringify(previous) === JSON.stringify(g) ? previous : g); setJobs(j.jobs); setSettings(config); setOnline(true)
    } catch { setOnline(false) }
  }, [])
  const quickUpload = async files => {
    const selected = Array.from(files || [])
    if (!selected.length) return
    let added = 0, duplicate = 0
    try {
      for (const file of selected) {
        const result = await request('/files', { method: 'POST', headers: { 'X-Filename': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' }, body: file })
        result.duplicate ? duplicate++ : added++
      }
      notify(`${added}개 자료를 저장했습니다${duplicate ? ` · 중복 ${duplicate}개` : ''}`)
      refresh()
    } catch (error) { notify(error.message, true) }
  }
  useEffect(() => { refresh(); const interval = setInterval(refresh, 3000); return () => { clearInterval(interval); clearTimeout(timer.current) } }, [refresh])
  const search = async (value = query, ask = false) => {
    const text = value.trim(); if (!text) return
    const sequence = ++searchRequest.current
    lastSearch.current = text
    setQuery(text); setPage('search'); setSearched(true); setAsking(ask); setAnswer(null)
    try {
      if (ask) { const result = await request('/ask', json('POST', { question: text })); if (sequence === searchRequest.current) { setAnswer(result); setResults(result.sources) } }
      else { const result = await request(`/search?q=${encodeURIComponent(text)}`); if (sequence === searchRequest.current) setResults(result.results) }
    } catch (error) { if (sequence === searchRequest.current) notify(error.message, true) } finally { if (sequence === searchRequest.current) setAsking(false) }
  }
  useEffect(() => {
    const text = query.trim()
    if (page !== 'search' || !text || text === lastSearch.current) return
    const sequence = ++searchRequest.current
    if (asking) { setAsking(false); return }
    const timerId = setTimeout(async () => {
      try { const result = await request(`/search?q=${encodeURIComponent(text)}`); if (sequence === searchRequest.current) { lastSearch.current = text; setResults(result.results); setSearched(true) } }
      catch (error) { if (sequence === searchRequest.current) notify(error.message, true) }
    }, 280)
    return () => clearTimeout(timerId)
  }, [query, page, asking, notify])
  const selectMapDocument = useCallback((id, focus = true) => { setSelectedDocumentId(id); setFocusId(focus ? `doc:${id}` : '') }, [])
  const openDocumentOnMap = useCallback(id => { selectMapDocument(id); setPage('map') }, [selectMapDocument])
  const closeMapSelection = useCallback(() => { setSelectedDocumentId(null); setFocusId('') }, [])
  const openTopic = tag => { setFilterTag(tag); setLibraryView('reef'); setPage('library') }
  const nav = [{ id: 'home', label: '대시보드', icon: 'home' }, { id: 'search', label: '통합 검색', icon: 'search' }, { id: 'library', label: '내 자료', icon: 'folder' }, { id: 'map', label: '산호초 지도', icon: 'map' }, { id: 'sharing', label: '공유 관리', icon: 'mail' }, { id: 'settings', label: '설정', icon: 'settings' }]
  const title = { home: '대시보드', search: '통합 검색', library: '내 자료', map: '산호초 지도', sharing: '공유 관리', settings: '설정' }[page]
  return <div className={`app-shell ${backgroundAnimation && pageVisible ? 'ocean-motion-on' : 'ocean-motion-paused'}`}><div className="ocean-atmosphere" aria-hidden="true"><div className="ocean-particles" />{BUBBLES.map((bubble, index) => <span key={index} className="ocean-bubble" style={{ '--bubble-x': bubble.left, '--bubble-size': bubble.size, '--bubble-duration': bubble.duration, '--bubble-delay': bubble.delay, '--bubble-drift': bubble.drift }}><i /></span>)}</div><aside className="sidebar"><button className="brand" onClick={() => setPage('home')}><span className="brand-mark" aria-hidden="true"><svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg"><path d="M16 26V12M16 20l-6-5v-4M16 17l6-5V8M16 24l-8-4v-3M16 22l8-5v-3" stroke="#187684" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/><circle cx="16" cy="9" r="2.5" fill="#E4927F"/><circle cx="10" cy="9" r="2" fill="#E4927F"/><circle cx="22" cy="6.5" r="2" fill="#E4927F"/><circle cx="8" cy="15.5" r="1.8" fill="#E4927F"/><circle cx="24" cy="12.5" r="1.8" fill="#E4927F"/><path d="M10 26h12" stroke="#187684" strokeWidth="2.5" strokeLinecap="round"/></svg></span><span><strong>CORAL</strong><small>MY OCEAN</small></span></button><div className="sidebar-section-label">WORKSPACE</div><nav>{nav.map(item => <button key={item.id} className={`nav-item ${page === item.id ? 'active' : ''}`} onClick={() => setPage(item.id)}><Icon name={item.icon} size={19} />{item.label}{item.id === 'library' && <em>{stats.total}</em>}</button>)}</nav><div className="sidebar-divider" /><div className="sidebar-section-label">최근 주제</div><div className="sidebar-topics">{stats.top_tags?.length ? stats.top_tags.slice(0, 5).map(item => <button key={item.name} onClick={() => openTopic(item.name)}><span className="sidebar-topic-dot" />{item.name}<em>{item.count}</em></button>) : <p>자료를 저장하면 주제가 생깁니다.</p>}</div><div className="sidebar-bottom"><div className="sidebar-tip"><Icon name="spark" size={18} /><strong>나의 두 번째 기억</strong><p>모아둔 자료를 찾는 데 시간을 쓰지 마세요.</p></div><div className="local-status"><span className={online ? 'online-dot' : 'offline-dot'} />{online ? '서버 연결됨' : '서버 연결 대기'}</div></div></aside>
    <div className="main-area"><header className="topbar"><div className="breadcrumb">내 공간 <span>/</span> <strong>{title}</strong></div><div className="topbar-actions"><span className="topbar-date">{new Date().toLocaleDateString('ko-KR', { year: 'numeric', month: 'long', day: 'numeric' })}</span><button className="primary add-button" onClick={() => setUpload(true)}><Icon name="upload" size={17} /> 자료 추가</button></div></header><main className={`content page-${page}`}>
      {page === 'home' && <><div className="home-intro"><div className="eyebrow">CORAL · YOUR PERSONAL OCEAN</div><h1>자료를 바다에 맡겨두세요.<br /><span>필요할 때 다시 찾아드릴게요.</span></h1><p>문서, 사진, 링크, 메모까지. 흩어진 정보를 한곳에 저장하고<br className="desktop-break" /> 기억나는 단서만으로 다시 발견하세요.</p><div className="hero-glow" /><div className="hero-orbit orbit-one" /><div className="hero-orbit orbit-two" /><div className="hero-point point-one" /><div className="hero-point point-two" /><div className="hero-point point-three" /></div><div className="quick-grid"><button className="quick-drop" onClick={() => setUpload(true)} onDragOver={event => event.preventDefault()} onDrop={event => { event.preventDefault(); quickUpload(event.dataTransfer.files) }}><div className="quick-icon"><Icon name="upload" size={25} /></div><strong>여기에 자료를 놓아주세요</strong><span>파일, 스크린샷, PDF 무엇이든 시작해 보세요</span><b>자료 추가하기 <Icon name="arrow" size={16} /></b></button><div className="quick-search"><div className="quick-icon pale"><Icon name="search" size={25} /></div><strong>어떤 자료를 찾으세요?</strong><span>정확한 제목이 기억나지 않아도 괜찮아요</span><form onSubmit={event => { event.preventDefault(); search() }}><input value={query} onChange={event => setQuery(event.target.value)} placeholder="예: 지난번 저장한 브랜드 사례" /><button aria-label="검색"><Icon name="arrow" size={17} /></button></form></div></div><div className="stats-grid"><div className="stat-card"><span>보관한 자료</span><strong>{stats.total}<em>개</em></strong><small>내 모든 자료의 출발점</small></div><div className="stat-card"><span>검색 가능한 자료</span><strong>{stats.ready}<em>개</em></strong><small>원문에서 찾을 수 있어요</small></div><div className="stat-card"><span>발견한 주제</span><strong>{stats.topics}<em>개</em></strong><small>자동으로 연결된 생각들</small></div><div className="stat-card active-stat"><span>진행 중인 정리</span><strong>{stats.active_jobs}<em>개</em></strong><small>{stats.active_jobs ? '백그라운드에서 정리 중' : '모든 자료가 정리됐어요'}</small></div></div><div className="section-heading"><div><span className="eyebrow">RECENTLY SAVED</span><h2>최근 보관한 자료</h2></div><button className="text-button" onClick={() => setPage('library')}>전체 보기 <Icon name="arrow" size={16} /></button></div><div className="recent-list">{docs.length ? docs.slice(0, 5).map(doc => <FileCard key={doc.id} doc={doc} onOpen={setDetailId} compact />) : <div className="empty-state"><span>▧</span><h3>아직 보관한 자료가 없어요</h3><p>첫 파일이나 링크를 저장하면 자동으로 정리해 드립니다.</p><button className="primary small" onClick={() => setUpload(true)}>첫 자료 추가하기</button></div>}</div></>}
      {page === 'search' && <><div className="page-heading"><span className="eyebrow">FIND WHAT MATTERS</span><h1>기억나는 대로 검색하세요</h1><p>제목, 내용, 주제 또는 흐릿한 단서도 좋습니다.</p></div><form className="search-bar" onSubmit={event => { event.preventDefault(); search() }}><Icon name="search" size={22} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder="찾고 싶은 자료를 입력하세요" autoFocus /><button className="primary" type="submit">검색</button></form><div className="search-tools"><button onClick={() => search(query, true)} disabled={!query.trim() || asking}><Icon name="spark" size={16} /> {asking ? '답변 작성 중…' : '저장 자료로 답변하기'}</button><span>답변에는 사용한 자료가 함께 표시됩니다</span></div>{answer && <div className="answer-box"><div className="section-label"><Icon name="spark" size={18} /> 자료 기반 답변 <span className="answer-mode">{answer.source === 'local-rules' ? '기본 요약' : 'AI 분석'}</span></div><p>{answer.answer}</p></div>}{searched && <div className="section-heading search-results-heading"><div><span className="eyebrow">SEARCH RESULTS</span><h2>검색 결과 <em>{results.length}</em></h2></div></div>}{searched ? results.length ? <div className="result-list">{results.map(doc => <button key={doc.id} className="result-card" onClick={() => openDocumentOnMap(doc.id)}><span className="result-icon">{iconFor(doc.original_name)}</span><span><span className="result-top"><strong>{doc.title}</strong><small>{dateText(doc.created_at)}</small></span><p>{doc.snippet || doc.summary}</p><span className="result-bottom"><span className="source-locator">{doc.locator || '원문'}</span>{doc.tags?.slice(0, 3).map(tag => <em key={tag}>{tag}</em>)}</span></span><Icon name="arrow" size={17} /></button>)}</div> : <div className="empty-state search-empty"><span>⌕</span><h3>일치하는 자료가 없어요</h3><p>다른 단어로 검색하거나 새 자료를 저장해 보세요.</p></div> : <div className="search-suggestion"><span>이렇게 물어보세요</span>{['지난번 저장한 브랜드 사례', '학교 과제 관련 PDF', '여행 계획 메모'].map(example => <button key={example} onClick={() => search(example)}>{example} ↗</button>)}</div>}</>}
      {page === 'library' && <>
        <div className="page-heading row"><div><span className="eyebrow">YOUR CORAL COLLECTION</span><h1>내 자료 바다</h1><p>카테고리 산호초에서 문서 가지를 탐색하고 원문을 열어보세요.</p></div><div><button className="secondary" disabled={!docs.length} onClick={() => setShare({ documents: docs, title: '내 자료' })}>여러 자료 선택 · 공유 / ZIP</button> <button className="secondary" onClick={() => setUpload(true)}>+ 자료 추가</button></div></div>
        <div className="library-toolbar"><div className="tag-filters"><button className={!filterTag ? 'active' : ''} onClick={() => setFilterTag('')}>전체 <em>{stats.total}</em></button>{stats.top_tags?.map(item => <button key={item.name} className={filterTag === item.name ? 'active' : ''} onClick={() => setFilterTag(item.name)}>{item.name} <em>{item.count}</em></button>)}</div><div className="segmented library-view-switch"><button className={libraryView === 'reef' ? 'active' : ''} aria-pressed={libraryView === 'reef'} onClick={() => setLibraryView('reef')}>산호초</button><button className={libraryView === 'cards' ? 'active' : ''} aria-pressed={libraryView === 'cards'} onClick={() => setLibraryView('cards')}>목록</button></div></div>
        {libraryView === 'reef' ? <Suspense fallback={<div className="map-empty">산호초를 준비하고 있습니다…</div>}><CoralMap graph={graph} activeTopic={filterTag} focusId={focusId} selectedDocumentId={selectedDocumentId} onSelectDocument={selectMapDocument} onCloseSelection={closeMapSelection} onFilterTopic={setFilterTag} onChanged={refresh} request={request} notify={notify} /></Suspense> : <><p className="library-count-note">최근 자료를 목록으로 표시합니다. 전체 구조는 산호초 보기에서 볼 수 있습니다.</p><div className="library-grid">{docs.filter(doc => !filterTag || doc.category === filterTag).map(doc => <FileCard key={doc.id} doc={doc} onOpen={setDetailId} />)}</div>{!docs.length && <div className="empty-state"><span>▤</span><h3>자료를 기다리고 있어요</h3><p>어떤 형식이든 저장하면 이곳에 나타납니다.</p><button className="primary small" onClick={() => setUpload(true)}>자료 추가</button></div>}{docs.length && filterTag && !docs.some(doc => doc.category === filterTag) && <div className="empty-state"><h3>이 주제의 자료가 목록에 보이지 않아요</h3><p>산호초 보기에서 모든 자료를 확인하거나 검색해 보세요.</p></div>}</>}
      </>}
      {page === 'map' && <><div className="page-heading map-heading"><span className="eyebrow">DIVE INTO YOUR KNOWLEDGE</span><h1>산호초 지도</h1><p>카테고리마다 자란 산호초로 들어가 문서 가지를 직접 탐색하세요.</p></div><Suspense fallback={<div className="map-empty">산호초를 준비하고 있습니다…</div>}><CoralMap graph={graph} focusId={focusId} selectedDocumentId={selectedDocumentId} onSelectDocument={selectMapDocument} onCloseSelection={closeMapSelection} onFilterTopic={openTopic} onChanged={refresh} request={request} notify={notify} /></Suspense></>}
      {page === 'settings' && <><div className="page-heading"><span className="eyebrow">YOUR SPACE, YOUR RULES</span><h1>설정과 데이터 관리</h1><p>자료의 원본과 데이터베이스는 이 컴퓨터에 보관됩니다.</p></div><div className="settings-grid"><section className="setting-card"><div className="setting-icon"><Icon name="spark" /></div><h2>AI 분석 방식</h2><p>현재 제공자: <strong>{settings?.provider === 'none' ? '기본 로컬 분류' : settings?.provider || '확인 중'}</strong></p><p>모델: {settings?.provider === 'none' ? '연결된 모델 없음' : settings?.model || '연결된 모델 없음'}</p><div className="notice">ChatGPT 구독은 이 웹서비스의 자동 API 사용권과 별도입니다. 외부 AI 사용 시 별도 API 키가 필요합니다.</div><small>제공자는 .env 파일에서 설정한 후 컨테이너를 다시 시작하세요.</small></section><section className="setting-card"><div className="setting-icon green"><Icon name="folder" /></div><h2>원본과 백업</h2><p>저장 경로: <code>{settings?.data_path || '/data'}</code></p><p>파일당 최대 {settings?.max_file_mb || 200}MB · 원본은 변경하지 않고 보관</p><a className="secondary download-backup" href="/api/backup" download>전체 백업 다운로드 ↗</a><small>복원은 README의 절차에 따라 서비스를 멈춘 뒤 진행합니다.</small></section><section className="setting-card wide"><div className="setting-icon amber"><Icon name="upload" /></div><h2>처리 현황</h2><p>실패하거나 일부만 추출된 자료는 원본이 남아 있으며 상세 화면에서 다시 분석할 수 있습니다.</p><div className="job-list">{jobs.slice(0, 8).map(job => <div key={job.id}><span className={`job-dot ${job.state}`} /><strong>{job.title}</strong><small>{job.state === 'done' ? '완료' : job.state === 'failed' ? '실패' : job.step}</small></div>)}{!jobs.length && <span className="muted">아직 처리한 자료가 없습니다.</span>}</div></section></div></>}
    {page === 'settings' && <ReclassifyPanel documents={docs} request={request} onChanged={refresh} notify={notify} />}
    {page === 'sharing' && <><div className="page-heading"><span className="eyebrow">CORAL MAIL</span><h1>공유 관리</h1><p>연결한 계정과 발송 결과를 확인합니다.</p></div><MailSettings available={settings?.mail_available} request={request} notify={notify} /></>}
    {page === 'settings' && <MailSettings available={settings?.mail_available} request={request} notify={notify} />}
    {page === 'settings' && <section className="setting-card ocean-setting"><h2>바닷속 배경</h2><p>기포와 부유물의 움직임을 조절합니다. 창이 비활성화되면 애니메이션은 자동으로 멈춥니다.</p><label><input type="checkbox" checked={backgroundAnimation} onChange={event => setBackgroundAnimation(event.target.checked)} /> 배경 애니메이션 켜기</label></section>}
    </main></div>{upload && <UploadModal onClose={() => setUpload(false)} onCreated={refresh} notify={notify} />}{detailId && <Detail id={detailId} onClose={() => setDetailId(null)} onChanged={refresh} onShowMap={id => { openDocumentOnMap(id); setDetailId(null) }} notify={notify} />}{share && <ShareModal documents={share.documents} title={share.title} available={settings?.mail_available} request={request} onClose={() => setShare(null)} notify={notify} />}{toast && <div className={`toast ${toast.error ? 'error' : ''}`} role="status">{toast.message}<button onClick={() => setToast(null)}>×</button></div>}</div>
}
