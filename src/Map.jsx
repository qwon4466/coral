import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { buildReefLayout } from './reefLayout.js'
import AnalysisPanel from './AnalysisPanel.jsx'
import MergePanel from './MergePanel.jsx'

const short = label => label?.length > 17 ? `${label.slice(0, 16)}…` : label

function Fish({ edge, moving, active, onSelect, onHover }) {
  const a = edge.fromBranch, b = edge.toBranch
  const x = (a.x + b.x) / 2, y = (a.y + b.y) / 2 - Math.min(95, 35 + Math.abs(a.x - b.x) * .1)
  const path = `M ${a.x} ${a.y} Q ${x} ${y} ${b.x} ${b.y}`
  const size = 8 + edge.score * 8
  const tooltip = `${a.node.label} ↔ ${b.node.label}\n${edge.common?.join(', ') || ''}\n${edge.reason || ''}`
  return <g className={`fish-relation ${active ? 'active' : ''}`}>
    <path d={path} className="fish-route" fill="none" />
    <g className="fish-body" transform={moving ? undefined : `translate(${x} ${y})`} onPointerDown={event => event.stopPropagation()} onClick={() => onSelect(edge)} onMouseEnter={() => onHover(edge)} onMouseLeave={() => onHover(null)} onFocus={() => onHover(edge)} onBlur={() => onHover(null)} tabIndex="0" role="button" aria-label={`${a.node.label}와 ${b.node.label}의 연관 관계`} onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onSelect(edge) } }}>
      <ellipse cx="0" cy="0" rx={size} ry={size * .52} fill={active ? '#ffe5a7' : '#a8e4df'} stroke="#ecfff0" strokeWidth="1.2" />
      <path d={`M ${-size * .8} 0 L ${-size * 1.65} ${-size * .56} L ${-size * 1.65} ${size * .56} Z`} fill={active ? '#ffca91' : '#75c9ca'} />
      <circle cx={size * .55} cy={-size * .15} r="1.6" fill="#0a4356" /><title>{tooltip}</title>
      {moving && <animateMotion dur={`${Math.max(4, 9 - edge.score * 4)}s`} repeatCount="indefinite" rotate="auto" path={path} keyPoints="0;1;0" keyTimes="0;.5;1" calcMode="linear" />}
    </g>
  </g>
}

function Reef2D({ layout, focusId, selectedDocumentId, selectedReefId, onDocument, onReef, onFish, animationsOn }) {
  const initial = () => ({ x: layout.bounds.minX - 40, y: layout.bounds.minY - 35,
    w: layout.bounds.maxX - layout.bounds.minX + 80, h: layout.bounds.maxY - layout.bounds.minY + 80 })
  const [view, setView] = useState(initial)
  const [hovered, setHovered] = useState(null)
  const [visible, setVisible] = useState(true)
  const [reducedMotion, setReducedMotion] = useState(false)
  const interacted = useRef(false), drag = useRef(null), surface = useRef(null), intersects = useRef(true)
  useEffect(() => { if (!interacted.current) setView(initial()) }, [layout.bounds.minX, layout.bounds.maxX, layout.bounds.minY, layout.bounds.maxY])
  useEffect(() => {
    if (!focusId) return
    const reef = layout.reefs.find(item => item.node.id === focusId || item.branches.some(branch => branch.node.id === focusId))
    if (!reef) return
    const branch = reef.branches.find(item => item.node.id === focusId)
    setView(current => ({ ...current, x: (branch?.x ?? reef.baseX) - current.w / 2,
      y: (branch?.y ?? reef.baseY) - current.h / 2 }))
  }, [focusId, layout])
  useEffect(() => {
    const observer = new IntersectionObserver(entries => { intersects.current = !!entries[0]?.isIntersecting; setVisible(intersects.current && !document.hidden) })
    if (surface.current) observer.observe(surface.current)
    const visibility = () => setVisible(!document.hidden && intersects.current)
    document.addEventListener('visibilitychange', visibility)
    const media = window.matchMedia('(prefers-reduced-motion: reduce)')
    const changed = () => setReducedMotion(media.matches)
    changed(); media.addEventListener('change', changed)
    return () => { observer.disconnect(); document.removeEventListener('visibilitychange', visibility); media.removeEventListener('change', changed) }
  }, [])
  const zoom = factor => { interacted.current = true; setView(current => {
    const w = Math.max(185, Math.min(Math.max(layout.width * 2, 1500), current.w * factor))
    const h = current.h * w / current.w
    return { x: current.x + (current.w - w) / 2, y: current.y + (current.h - h) / 2, w, h }
  }) }
  const keySelect = (event, fn) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); fn() } }
  const selectedKey = selectedDocumentId ? `doc:${selectedDocumentId}` : ''
  const relatedToSelected = edge => selectedKey && (edge.from === selectedKey || edge.to === selectedKey)
  const relations = (selectedKey ? [...layout.relations.filter(relatedToSelected), ...layout.relations.filter(edge => !relatedToSelected(edge))] : layout.relations)
    .filter(edge => edge.score >= .46 || relatedToSelected(edge)).slice(0, 12)
  const moving = animationsOn && visible && !reducedMotion
  return <div className="map-surface map-2d" ref={surface}>
    <svg viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`} aria-label="카테고리 산호초, 세부 주제 군체와 문서 가지를 탐색하는 지도"
      onPointerDown={event => { drag.current = { x: event.clientX, y: event.clientY, view }; event.currentTarget.setPointerCapture(event.pointerId) }}
      onPointerMove={event => { if (!drag.current) return; interacted.current = true; const rect = event.currentTarget.getBoundingClientRect(); setView({ ...drag.current.view,
        x: drag.current.view.x - (event.clientX - drag.current.x) * drag.current.view.w / rect.width,
        y: drag.current.view.y - (event.clientY - drag.current.y) * drag.current.view.h / rect.height }) }}
      onPointerUp={() => { drag.current = null }} onPointerCancel={() => { drag.current = null }}
      onWheel={event => { event.preventDefault(); zoom(event.deltaY > 0 ? 1.13 : .88) }}>
      <defs><linearGradient id="coral-water" x2="0" y2="1"><stop stopColor="#07364f" /><stop offset=".6" stopColor="#0d5a70" /><stop offset="1" stopColor="#154b5f" /></linearGradient><pattern id="coral-bubbles" width="90" height="110" patternUnits="userSpaceOnUse"><circle cx="18" cy="28" r="2" fill="#e0f8f1" opacity=".22" /><circle cx="69" cy="80" r="3" fill="#e0f8f1" opacity=".14" /></pattern></defs>
      <rect x="-10000" y="-10000" width="20000" height="20000" fill="url(#coral-water)" /><rect x="-10000" y="-10000" width="20000" height="20000" fill="url(#coral-bubbles)" />
      {layout.reefs.map(reef => <g key={`zone:${reef.node.id}`} pointerEvents="none"><rect x={reef.baseX - 246} y={reef.baseY - 606} width="492" height="640" rx="30" fill={reef.zoneColor} opacity=".09" /><text x={reef.baseX - 215} y={reef.baseY - 557} className="coral-zone-label">{reef.node.primary_category || reef.node.category || reef.node.label} 영역</text></g>)}
      {layout.reefs.map(reef => <g key={reef.node.id} className={`coral-reef ${selectedReefId === reef.node.id || selectedKey && reef.branches.some(branch => branch.node.id === selectedKey) ? 'selected' : ''}`}>
        <ellipse cx={reef.baseX} cy={reef.baseY + 13} rx={78 + reef.growth * 42} ry="20" fill="#e9d9ba" opacity=".75" /><ellipse cx={reef.baseX} cy={reef.baseY + 6} rx={48 + reef.growth * 25} ry="17" fill="#d7c3a0" />
        <path d={`M ${reef.baseX} ${reef.baseY} C ${reef.baseX - 16} ${reef.baseY - 60}, ${reef.baseX + 14} ${reef.topY + 50}, ${reef.baseX} ${reef.topY}`} fill="none" stroke={reef.color} strokeWidth={9 + reef.growth * 6} strokeLinecap="round" />
        {reef.colonies.map(colony => <g className="coral-colony" key={colony.label}>
          <path d={`M ${reef.baseX} ${colony.y + 25} Q ${colony.x} ${colony.y + 15} ${colony.x} ${colony.y}`} fill="none" stroke={reef.color} strokeWidth="7" strokeLinecap="round" />
          <circle cx={colony.x} cy={colony.y} r={11 + Math.min(8, colony.members.length)} fill={reef.color} stroke="#fff8ea" strokeWidth="2" />
          <text x={colony.x} y={colony.y + 35} textAnchor="middle" className="coral-colony-label">{short(colony.label)} · {colony.members.length}</text>
          {colony.branches.map(branch => <g key={branch.node.id} className={`coral-branch ${selectedKey === branch.node.id ? 'selected' : ''}`} role="button" tabIndex="0" aria-label={`문서 ${branch.node.label}`} onPointerDown={event => event.stopPropagation()} onClick={() => onDocument(branch.node.document_id)} onKeyDown={event => keySelect(event, () => onDocument(branch.node.document_id))}>
            <path d={`M ${colony.x} ${colony.y} Q ${(colony.x + branch.x) / 2} ${branch.y + 18} ${branch.x} ${branch.y}`} fill="none" stroke={reef.color} strokeWidth={4 + reef.growth * 2} strokeLinecap="round" />
            <circle cx={branch.x} cy={branch.y} r={selectedKey === branch.node.id ? 14 : 10} fill="#fff8ea" stroke={reef.color} strokeWidth="3" /><circle cx={branch.x} cy={branch.y} r="3" fill={reef.color} />
            {(reef.branches.length <= 12 || selectedKey === branch.node.id) && <text className="coral-doc-label" x={branch.x} y={branch.y - 18} textAnchor="middle">{short(branch.node.label)}</text>}<title>{branch.node.label}</title>
          </g>)}
        </g>)}
        <g className="coral-topic" role="button" tabIndex="0" aria-label={`${reef.node.label} 산호초, 문서 ${reef.branches.length}개`} onPointerDown={event => event.stopPropagation()} onClick={() => onReef(reef.node.id)} onKeyDown={event => keySelect(event, () => onReef(reef.node.id))}>
          <circle cx={reef.baseX} cy={reef.baseY - 48} r={18 + reef.growth * 9} fill={reef.color} stroke="#fff8ea" strokeWidth="3" /><text className="coral-topic-label" x={reef.baseX} y={reef.baseY + 47} textAnchor="middle">{reef.node.label} · {reef.branches.length}</text><title>{reef.node.label} 산호초</title>
        </g>
      </g>)}
      {relations.map(edge => <Fish key={`${edge.from}-${edge.to}-${edge.fromBranch.x}-${edge.toBranch.x}`} edge={edge} moving={moving} active={!!relatedToSelected(edge)} onSelect={onFish} onHover={setHovered} />)}
    </svg>
    {hovered && <div className="fish-tooltip"><strong>{hovered.fromBranch.node.label} ↔ {hovered.toBranch.node.label}</strong><span>{hovered.common?.join(', ')}</span><small>{hovered.reason}</small></div>}
    <div className="map-hint map-hint-2d">드래그로 이동 · 휠로 확대 · 가지를 눌러 분석</div>
    <div className="map-zoom"><button onClick={() => zoom(.8)} aria-label="확대">+</button><button onClick={() => zoom(1.25)} aria-label="축소">−</button><button onClick={() => { interacted.current = false; setView(initial()) }} aria-label="전체 보기">⌂</button></div>
  </div>
}

export default function CoralMap({ graph, activeTopic = '', focusId, selectedDocumentId, onSelectDocument, onCloseSelection, onFilterTopic, onChanged, request, notify }) {
  const [selectedReefId, setSelectedReefId] = useState(null)
  const [animationsOn, setAnimationsOn] = useState(true)
  const [explorerOpen, setExplorerOpen] = useState(false)
  const [panelWidth, setPanelWidth] = useState(35)
  const [expanded, setExpanded] = useState(false)
  const [savedAnchors, setSavedAnchors] = useState(() => {
    try { return JSON.parse(localStorage.getItem('coral.reef-anchors.v1') || '{}') } catch { return {} }
  })
  const layoutRef = useRef(null)
  const layout = useMemo(() => buildReefLayout(graph, activeTopic, savedAnchors), [graph, activeTopic, savedAnchors])
  useEffect(() => {
    if (JSON.stringify(savedAnchors) === JSON.stringify(layout.anchors)) return
    setSavedAnchors(layout.anchors)
    try { localStorage.setItem('coral.reef-anchors.v1', JSON.stringify(layout.anchors)) } catch { /* Browsers may disable local storage. */ }
  }, [layout.anchors, savedAnchors])
  const selectDocument = useCallback(id => { if (activeTopic && !layout.reefs.some(item => item.branches.some(branch => branch.node.document_id === id))) onFilterTopic(''); setSelectedReefId(null); onSelectDocument(id) }, [activeTopic, layout, onFilterTopic, onSelectDocument])
  const selectReef = useCallback(id => { onCloseSelection(); setSelectedReefId(id); setExplorerOpen(false) }, [onCloseSelection])
  const fishSelect = useCallback(edge => {
    const from = edge.fromBranch.node.document_id, to = edge.toBranch.node.document_id
    selectDocument(selectedDocumentId === from ? to : from)
  }, [selectDocument, selectedDocumentId])
  const reef = layout.reefs.find(item => item.node.id === selectedReefId)
  const selectedNode = layout.reefs.flatMap(item => item.branches.map(branch => branch.node)).find(node => node.document_id === selectedDocumentId)
  const categories = ['학업', '작업', '개인', '기타']
  const close = () => { onCloseSelection(); setSelectedReefId(null); setExpanded(false) }
  const resize = event => {
    const rect = layoutRef.current?.getBoundingClientRect()
    if (rect) setPanelWidth(Math.max(25, Math.min(70, (rect.right - event.clientX) / rect.width * 100)))
  }
  return <div ref={layoutRef} style={{ '--panel-width': `${panelWidth}%` }} className={`atlas-layout coral-layout ${selectedDocumentId || reef ? 'has-analysis' : ''} ${expanded ? 'expanded' : ''}`}><div className="atlas-main">
    <div className="atlas-toolbar"><div><span className="live-dot" /> {layout.reefs.length}개 산호초 · {layout.documentCount}개 문서</div><div className="coral-toolbar-actions"><button className="secondary small" onClick={() => setExplorerOpen(value => !value)} aria-expanded={explorerOpen}>산호초 목록</button><button className="secondary small" onClick={() => setAnimationsOn(value => !value)} aria-pressed={animationsOn}>물고기 유영 {animationsOn ? '켜짐' : '꺼짐'}</button></div></div>
    {layout.reefs.length ? <Reef2D layout={layout} focusId={focusId} selectedDocumentId={selectedDocumentId} selectedReefId={selectedReefId} onDocument={selectDocument} onReef={selectReef} onFish={fishSelect} animationsOn={animationsOn} /> : <div className="map-empty"><div className="empty-coral">🪸</div><h3>아직 자라난 산호초가 없어요</h3><p>첫 자료를 저장하면 카테고리 산호초에서 문서 가지가 자라납니다.</p></div>}
    {explorerOpen && <div className="coral-explorer-popover"><strong>산호초 목록</strong>{layout.reefs.map(item => <button key={item.node.id} onClick={() => selectReef(item.node.id)}><span className="topic-mini" style={{ background: item.color }} />{item.node.primary_category && item.node.primary_category !== item.node.label ? `${item.node.primary_category} / ` : ''}{item.node.label}<em>{item.branches.length}</em></button>)}{activeTopic && <button onClick={() => onFilterTopic('')}>전체 산호초 보기</button>}</div>}
    <div className="atlas-footer"><span>영역은 사용 목적 · 산호초는 과목/프로젝트 · 군체는 문서 유형 · 가지는 문서 · 물고기는 확인된 연관 관계</span></div>
  </div>{(selectedDocumentId || reef) && <><div className="coral-resizer" role="separator" aria-label="산호초와 분석 패널 크기 조절" aria-orientation="vertical" tabIndex="0" onPointerDown={event => { event.currentTarget.setPointerCapture(event.pointerId); resize(event) }} onPointerMove={event => { if (event.currentTarget.hasPointerCapture(event.pointerId)) resize(event) }} onKeyDown={event => { if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') { event.preventDefault(); setPanelWidth(value => Math.max(25, Math.min(70, value + (event.key === 'ArrowLeft' ? 5 : -5)))) } }} /><aside className="atlas-aside coral-aside">{selectedDocumentId ? <AnalysisPanel id={selectedDocumentId} fallback={selectedNode} categories={categories} request={request} onClose={close} onRelated={selectDocument} onChanged={onChanged} notify={notify} expanded={expanded} onToggleExpand={() => setExpanded(value => !value)} /> : <MergePanel reef={reef} request={request} onClose={close} onSaved={id => { onChanged(); selectDocument(id) }} notify={notify} />}</aside></>}</div>
}
