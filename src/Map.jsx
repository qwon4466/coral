import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { buildReefLayout } from './reefLayout.js'
import AnalysisPanel from './AnalysisPanel.jsx'
import MergePanel from './MergePanel.jsx'
import ReefTabs from './ReefTabs.jsx'
import { initialReefTabs, restoreReefTabs, openReefTab, updateReefTab, closeReefTab,
  reorderReefTab, closeOtherReefTabs, closeRightReefTabs } from './reefTabs.js'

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

function Reef2D({ layout, primaryLabels, tabId, camera, onCameraChange, focusId, selectedDocumentId, selectedReefId,
  onDocument, onReef, onReefContext, onFish, animationsOn, fullscreen, onFullscreen }) {
  const initial = () => ({ x: layout.bounds.minX - 40, y: layout.bounds.minY - 35,
    w: layout.bounds.maxX - layout.bounds.minX + 80, h: layout.bounds.maxY - layout.bounds.minY + 80 })
  const [view, setView] = useState(() => camera || initial())
  const [hovered, setHovered] = useState(null)
  const [visible, setVisible] = useState(true)
  const [reducedMotion, setReducedMotion] = useState(false)
  const interacted = useRef(!!camera), drag = useRef(null), surface = useRef(null), intersects = useRef(true)
  const viewRef = useRef(view)
  const updateView = (next, persist = true) => {
    const value = typeof next === 'function' ? next(viewRef.current) : next
    viewRef.current = value; setView(value); if (persist) onCameraChange(value)
  }
  useEffect(() => {
    const next = camera || initial()
    interacted.current = !!camera; viewRef.current = next; setView(next)
  }, [tabId])
  useEffect(() => { if (!interacted.current) updateView(initial()) }, [layout.bounds.minX, layout.bounds.maxX, layout.bounds.minY, layout.bounds.maxY])
  useEffect(() => {
    if (!focusId) return
    const reef = layout.reefs.find(item => item.node.id === focusId || item.branches.some(branch => branch.node.id === focusId))
    if (!reef) return
    const branch = reef.branches.find(item => item.node.id === focusId)
    interacted.current = true
    updateView(current => ({ ...current, x: (branch?.x ?? reef.baseX) - current.w / 2,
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
  const zoom = factor => { interacted.current = true; updateView(current => {
    const w = Math.max(185, Math.min(Math.max(layout.width * 2, 1500), current.w * factor))
    const h = current.h * w / current.w
    return { x: current.x + (current.w - w) / 2, y: current.y + (current.h - h) / 2, w, h }
  }) }
  const fit = () => {
    const rect = surface.current?.getBoundingClientRect()
    const contentWidth = layout.bounds.maxX - layout.bounds.minX + 48
    const contentHeight = layout.bounds.maxY - layout.bounds.minY + 48
    const aspect = rect?.width && rect?.height ? rect.width / rect.height : contentWidth / contentHeight
    const w = Math.max(contentWidth, contentHeight * aspect)
    const h = w / aspect
    interacted.current = true
    updateView({ x: (layout.bounds.minX + layout.bounds.maxX - w) / 2,
      y: (layout.bounds.minY + layout.bounds.maxY - h) / 2, w, h })
  }
  const resetZoom = () => {
    const rect = surface.current?.getBoundingClientRect()
    const aspect = rect?.width && rect?.height ? rect.width / rect.height : 1.5
    const w = Math.max(680, Math.min(1200, rect?.width || 900))
    const h = w / aspect
    interacted.current = true
    updateView({ x: (layout.bounds.minX + layout.bounds.maxX - w) / 2,
      y: (layout.bounds.minY + layout.bounds.maxY - h) / 2, w, h })
  }
  const keySelect = (event, fn) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); fn() } }
  const selectedKey = selectedDocumentId ? `doc:${selectedDocumentId}` : ''
  const relatedToSelected = edge => selectedKey && (edge.from === selectedKey || edge.to === selectedKey)
  const relations = (selectedKey ? [...layout.relations.filter(relatedToSelected), ...layout.relations.filter(edge => !relatedToSelected(edge))] : layout.relations)
    .filter(edge => edge.score >= .46 || relatedToSelected(edge)).slice(0, 12)
  const moving = animationsOn && visible && !reducedMotion
  const showBranchLabels = layout.documentCount <= 16 || layout.reefs.length <= 2 || view.w < 1100
  return <div className="map-surface map-2d" ref={surface}>
    <svg viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`} aria-label="큰 범주별 과목과 프로젝트 산호초, 해당 문서 가지를 탐색하는 지도"
      onPointerDown={event => { drag.current = { x: event.clientX, y: event.clientY, view: viewRef.current }; event.currentTarget.setPointerCapture(event.pointerId) }}
      onPointerMove={event => { if (!drag.current) return; interacted.current = true; const rect = event.currentTarget.getBoundingClientRect(); updateView({ ...drag.current.view,
        x: drag.current.view.x - (event.clientX - drag.current.x) * drag.current.view.w / rect.width,
        y: drag.current.view.y - (event.clientY - drag.current.y) * drag.current.view.h / rect.height }, false) }}
      onPointerUp={() => { if (drag.current) onCameraChange(viewRef.current); drag.current = null }} onPointerCancel={() => { if (drag.current) onCameraChange(viewRef.current); drag.current = null }}
      onWheel={event => { event.preventDefault(); zoom(event.deltaY > 0 ? 1.13 : .88) }}>
      <defs><linearGradient id="coral-water" x2="0" y2="1"><stop stopColor="#07364f" /><stop offset=".6" stopColor="#0d5a70" /><stop offset="1" stopColor="#154b5f" /></linearGradient><pattern id="coral-bubbles" width="90" height="110" patternUnits="userSpaceOnUse"><circle cx="18" cy="28" r="2" fill="#e0f8f1" opacity=".22" /><circle cx="69" cy="80" r="3" fill="#e0f8f1" opacity=".14" /></pattern></defs>
      <rect x="-10000" y="-10000" width="20000" height="20000" fill="url(#coral-water)" /><rect x="-10000" y="-10000" width="20000" height="20000" fill="url(#coral-bubbles)" />
      {layout.zones.map(zone => <g key={`category:${zone.primary}`} className="coral-category" pointerEvents="none"><path d={`M ${zone.minX + 18} ${zone.labelY + 10} H ${zone.maxX - 18}`} stroke={zone.color} strokeWidth="2" opacity=".4" /><text x={zone.minX + 22} y={zone.labelY} className="coral-zone-label">{primaryLabels[zone.primary] || zone.primary} · {zone.primary === '학업' ? '과목' : '하위 범주'} {zone.reefCount}개 · 자료 {zone.documentCount}개</text></g>)}
      {layout.reefs.map(reef => <g key={reef.node.id} className={`coral-reef ${selectedReefId === reef.node.id || selectedKey && reef.branches.some(branch => branch.node.id === selectedKey) ? 'selected' : ''}`}>
        <ellipse cx={reef.baseX} cy={reef.baseY + 13} rx={78 + reef.growth * 42} ry="20" fill="#e9d9ba" opacity=".75" /><ellipse cx={reef.baseX} cy={reef.baseY + 6} rx={48 + reef.growth * 25} ry="17" fill="#d7c3a0" />
        <path d={`M ${reef.baseX} ${reef.baseY} C ${reef.baseX - 16} ${reef.baseY - 60}, ${reef.baseX + 14} ${reef.topY + 50}, ${reef.baseX} ${reef.topY}`} fill="none" stroke={reef.color} strokeWidth={9 + reef.growth * 6} strokeLinecap="round" />
        {reef.branches.map(branch => <g key={branch.node.id} className={`coral-branch ${selectedKey === branch.node.id ? 'selected' : ''}`} role="button" tabIndex="0" aria-label={`문서 ${branch.node.label}`} onPointerDown={event => event.stopPropagation()} onClick={() => onDocument(branch.node.document_id)} onKeyDown={event => keySelect(event, () => onDocument(branch.node.document_id))}>
            <path d={`M ${reef.baseX} ${Math.min(reef.baseY - 60, branch.y + 52)} Q ${(reef.baseX + branch.x) / 2} ${branch.y + 19} ${branch.x} ${branch.y}`} fill="none" stroke={reef.color} strokeWidth={4 + reef.growth * 2} strokeLinecap="round" />
            {branch.node.dna_kind === 'supplement' && <circle cx={branch.x} cy={branch.y} r="17" fill="none" stroke="#bce9d0" strokeWidth="2" opacity=".9" />}
            {branch.node.dna_kind === 'new' && <circle cx={branch.x} cy={branch.y} r="17" fill="none" stroke="#ffe8a8" strokeWidth="2" opacity=".9" />}
            <circle cx={branch.x} cy={branch.y} r={selectedKey === branch.node.id ? 14 : 10} fill="#fff8ea" stroke={reef.color} strokeWidth="3" /><circle cx={branch.x} cy={branch.y} r="3" fill={reef.color} />
            {branch.node.dna_kind === 'potential_conflict' && <text x={branch.x + 13} y={branch.y - 9} className="coral-dna-review">!</text>}
            {(showBranchLabels && reef.branches.length <= 12 || selectedKey === branch.node.id) && <text className="coral-doc-label" x={branch.x} y={branch.y - 18} textAnchor="middle">{short(branch.node.label)}</text>}<title>{branch.node.label}</title>
          </g>)}
        <g className="coral-topic" role="button" tabIndex="0" aria-label={`${reef.node.display_label || reef.node.label} 산호초, 문서 ${reef.branches.length}개`} onPointerDown={event => event.stopPropagation()} onClick={event => onReef(reef.node.id, event)} onContextMenu={event => { event.preventDefault(); event.stopPropagation(); onReefContext(reef.node.id, event) }} onKeyDown={event => keySelect(event, () => onReef(reef.node.id, event))}>
          <circle cx={reef.baseX} cy={reef.baseY - 48} r={18 + reef.growth * 9} fill={reef.color} stroke="#fff8ea" strokeWidth="3" /><text className="coral-topic-label" x={reef.baseX} y={reef.baseY + 47} textAnchor="middle">{short(reef.node.display_label || reef.node.label)} · {reef.branches.length}</text><title>{reef.node.display_label || reef.node.label} 산호초</title>
        </g>
      </g>)}
      {relations.map(edge => <Fish key={`${edge.from}-${edge.to}-${edge.fromBranch.x}-${edge.toBranch.x}`} edge={edge} moving={moving} active={!!relatedToSelected(edge)} onSelect={onFish} onHover={setHovered} />)}
    </svg>
    {hovered && <div className="fish-tooltip"><strong>{hovered.fromBranch.node.label} ↔ {hovered.toBranch.node.label}</strong><span>{hovered.common?.join(', ')}</span><small>{hovered.reason}</small></div>}
    <div className="map-hint map-hint-2d">빈 공간을 드래그해 이동 · 휠 또는 +/−로 확대·축소 · 가지를 눌러 분석</div>
    <div className="map-zoom"><button onClick={() => zoom(.8)} aria-label="확대" title="확대">+</button><button onClick={() => zoom(1.25)} aria-label="축소" title="축소">−</button><button onClick={fit} aria-label="화면에 맞춤" title="화면에 맞춤">⌗</button><button onClick={resetZoom} aria-label="확대 초기화" title="확대 초기화">1:1</button><button onClick={onFullscreen} aria-label={fullscreen ? '전체 화면 닫기' : '전체 화면'} title={fullscreen ? '전체 화면 닫기' : '전체 화면'}>{fullscreen ? '⤢' : '⛶'}</button></div>
  </div>
}

export default function CoralMap({ graph, activeTopic = '', focusId, selectedDocumentId, onSelectDocument, onCloseSelection, onFilterTopic, onChanged, request, notify }) {
  const [tabState, setTabState] = useState(() => {
    try {
      const restored = restoreReefTabs(localStorage.getItem('coral.reef-tabs.v1'))
      return localStorage.getItem('coral.reef-layout.v5') ? restored : { ...restored,
        tabs: restored.tabs.map(tab => ({ ...tab, camera: null })) }
    } catch { return initialReefTabs() }
  })
  const latestTabs = useRef(tabState)
  useEffect(() => { try { localStorage.setItem('coral.reef-layout.v5', '1') } catch { /* Storage may be disabled. */ } }, [])
  latestTabs.current = tabState
  const [animationsOn, setAnimationsOn] = useState(true)
  const [renameOpen, setRenameOpen] = useState(false)
  const [renameCategory, setRenameCategory] = useState('')
  const [renameValue, setRenameValue] = useState('')
  const [renameBusy, setRenameBusy] = useState(false)
  const primaryLabels = graph.primary_labels || {}
  const [explorerOpen, setExplorerOpen] = useState(false)
  const [reefContext, setReefContext] = useState(null)
  const [fullscreen, setFullscreen] = useState(false)
  const [fullscreenFallback, setFullscreenFallback] = useState(false)
  const [savedAnchors, setSavedAnchors] = useState(() => {
    try { return JSON.parse(localStorage.getItem('coral.reef-anchors.v3') || '{}') } catch { return {} }
  })
  const layoutRef = useRef(null)
  const analysisRef = useRef(null)
  useEffect(() => {
    const changed = () => setFullscreen(document.fullscreenElement === layoutRef.current)
    document.addEventListener('fullscreenchange', changed)
    return () => document.removeEventListener('fullscreenchange', changed)
  }, [])
  useEffect(() => {
    if (!fullscreenFallback) return
    const escape = event => { if (event.key === 'Escape') setFullscreenFallback(false) }
    document.addEventListener('keydown', escape)
    return () => document.removeEventListener('keydown', escape)
  }, [fullscreenFallback])
  const activeTab = tabState.tabs.find(tab => tab.id === tabState.activeId) || tabState.tabs[0]
  const fullLayout = useMemo(() => buildReefLayout(graph, '', savedAnchors), [graph, savedAnchors])
  const layout = useMemo(() => buildReefLayout(graph, activeTab.scope, savedAnchors), [graph, activeTab.scope, savedAnchors])
  const shownLayout = useMemo(() => {
    const query = activeTab.search.trim().toLocaleLowerCase()
    if (!query) return layout
    const ids = layout.reefs.filter(reef => [reef.node.label, reef.node.display_label, reef.node.primary_category,
      ...reef.branches.map(branch => branch.node.label)].some(value => String(value || '').toLocaleLowerCase().includes(query)))
      .map(reef => reef.node.id)
    return buildReefLayout(graph, { kind: 'custom', reefIds: ids }, savedAnchors)
  }, [layout, activeTab.search, graph, savedAnchors])
  useEffect(() => {
    if (JSON.stringify(savedAnchors) === JSON.stringify(fullLayout.anchors)) return
    setSavedAnchors(fullLayout.anchors)
    try { localStorage.setItem('coral.reef-anchors.v3', JSON.stringify(fullLayout.anchors)) } catch { /* Storage may be disabled. */ }
  }, [fullLayout.anchors, savedAnchors])
  useEffect(() => {
    const timer = setTimeout(() => { try { localStorage.setItem('coral.reef-tabs.v1', JSON.stringify(tabState)) } catch { /* Storage may be disabled. */ } }, 250)
    return () => clearTimeout(timer)
  }, [tabState])
  useEffect(() => () => { try { localStorage.setItem('coral.reef-tabs.v1', JSON.stringify(latestTabs.current)) } catch { /* Storage may be disabled. */ } }, [])
  useEffect(() => {
    if (!activeTopic) return
    setTabState(previous => openReefTab(previous, { kind: 'primary', value: activeTopic }, activeTopic))
  }, [activeTopic])
  useEffect(() => {
    if (!focusId || !selectedDocumentId) return
    setTabState(previous => {
      const current = previous.tabs.find(tab => tab.id === previous.activeId)
      const visible = buildReefLayout(graph, current.scope, savedAnchors).reefs.some(reef => reef.branches.some(branch => branch.node.document_id === selectedDocumentId))
      const next = visible ? previous : openReefTab(previous, { kind: 'all' }, '전체 산호초')
      return updateReefTab(next, next.activeId, { selectedDocumentId, selectedReefId: null, analysisTab: 'summary' })
    })
  }, [focusId, selectedDocumentId])
  useEffect(() => {
    if (!reefContext) return
    const close = () => setReefContext(null)
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [reefContext])
  const syncSelection = tab => {
    if (tab?.selectedDocumentId) onSelectDocument(tab.selectedDocumentId, false)
    else onCloseSelection()
  }
  const activate = id => {
    const tab = tabState.tabs.find(item => item.id === id)
    if (!tab) return
    setTabState(previous => ({ ...previous, activeId: id }))
    syncSelection(tab); setExplorerOpen(false)
  }
  const openTab = (scope, name, customId) => {
    const next = openReefTab(tabState, scope, name, customId)
    setTabState(next)
    syncSelection(next.tabs.find(tab => tab.id === next.activeId)); setExplorerOpen(false)
  }
  const closeTab = id => {
    const next = closeReefTab(tabState, id)
    setTabState(next); syncSelection(next.tabs.find(tab => tab.id === next.activeId))
  }
  const closeOthers = id => {
    const next = closeOtherReefTabs(tabState, id)
    setTabState(next); syncSelection(next.tabs.find(tab => tab.id === next.activeId))
  }
  const closeRight = id => {
    const next = closeRightReefTabs(tabState, id)
    setTabState(next); syncSelection(next.tabs.find(tab => tab.id === next.activeId))
  }
  const updateActive = useCallback(patch => setTabState(previous => updateReefTab(previous, previous.activeId, patch)), [])
  const revealAnalysis = () => requestAnimationFrame(() => requestAnimationFrame(() => analysisRef.current?.scrollIntoView({
    behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'nearest' })))
  const selectDocument = id => {
    const visible = shownLayout.reefs.some(reef => reef.branches.some(branch => branch.node.document_id === id))
    setTabState(previous => {
      const next = visible ? previous : openReefTab(previous, { kind: 'all' }, '전체 산호초')
      return updateReefTab(next, next.activeId, { selectedDocumentId: id, selectedReefId: null, analysisTab: 'summary' })
    })
    onSelectDocument(id, false); setExplorerOpen(false); revealAnalysis()
  }
  const selectReef = (id, event) => {
    if (event?.ctrlKey || event?.metaKey) { const reef = fullLayout.reefs.find(item => item.node.id === id); openTab({ kind: 'reef', value: id }, reef?.node.display_label || reef?.node.label || '산호초'); return }
    updateActive({ selectedDocumentId: null, selectedReefId: id })
    onCloseSelection(); setExplorerOpen(false); revealAnalysis()
  }
  const fishSelect = edge => {
    const from = edge.fromBranch.node.document_id, to = edge.toBranch.node.document_id
    selectDocument(activeTab.selectedDocumentId === from ? to : from)
  }
  const reef = shownLayout.reefs.find(item => item.node.id === activeTab.selectedReefId)
  const currentDocumentId = activeTab.selectedDocumentId || (focusId ? selectedDocumentId : null)
  const selectedNode = shownLayout.reefs.flatMap(item => item.branches.map(branch => branch.node)).find(node => node.document_id === currentDocumentId)
  const categories = [...new Set(['학업', '작업', '개인', '기타', ...fullLayout.zones.map(zone => zone.primary)])]
  const close = () => { updateActive({ selectedDocumentId: null, selectedReefId: null, expanded: false }); onCloseSelection()
    requestAnimationFrame(() => layoutRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })) }
  const resize = event => {
    const rect = layoutRef.current?.getBoundingClientRect()
    if (rect) updateActive({ panelWidth: Math.max(25, Math.min(70, (rect.right - event.clientX) / rect.width * 100)), expanded: false })
  }
  const openReefContext = (id, event) => setReefContext({ id, x: event.clientX, y: event.clientY })
  const toggleFullscreen = async () => {
    if (fullscreenFallback) { setFullscreenFallback(false); return }
    try {
      if (document.fullscreenElement === layoutRef.current) await document.exitFullscreen()
      else await layoutRef.current?.requestFullscreen()
    } catch { setFullscreenFallback(true) }
  }
  const savePrimaryName = async event => {
    event.preventDefault()
    if (!renameCategory || !renameValue.trim() || renameBusy) return
    setRenameBusy(true)
    try {
      await request('/categories/display-name', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ primary_category: renameCategory, display_name: renameValue.trim() }) })
      await onChanged()
      setRenameOpen(false)
      notify('큰 범주 이름을 변경했습니다.')
    } catch (error) { notify(error.message, true) } finally { setRenameBusy(false) }
  }
  return <>
    <ReefTabs state={tabState} reefs={fullLayout.reefs} zones={fullLayout.zones} primaryLabels={primaryLabels} onActivate={activate} onOpen={openTab} onClose={closeTab}
      onReorder={(from, to) => setTabState(previous => reorderReefTab(previous, from, to))}
      onRename={(id, name) => setTabState(previous => updateReefTab(previous, id, { name }))}
      onPin={id => setTabState(previous => { const tab = previous.tabs.find(item => item.id === id); return updateReefTab(previous, id, { pinned: !tab?.pinned }) })}
      onCloseOthers={closeOthers} onCloseRight={closeRight} />
    <div ref={layoutRef} style={{ '--panel-width': `${activeTab.panelWidth}%` }} className={`atlas-layout coral-layout ${currentDocumentId || reef ? 'has-analysis' : ''} ${activeTab.expanded ? 'expanded' : ''} ${fullscreenFallback ? 'fullscreen-fallback' : ''}`}><div className="atlas-main">
      <div className="atlas-toolbar"><div><span className="live-dot" /> {shownLayout.reefs.length}개 산호초 · {shownLayout.documentCount}개 문서</div><div className="coral-toolbar-actions"><input className="reef-tab-search" aria-label="현재 탭 산호초 검색" placeholder="이 탭에서 찾기" value={activeTab.search} onChange={event => updateActive({ search: event.target.value })} /><button className="secondary small" onClick={() => { const first = fullLayout.zones[0]?.primary || ''; setRenameCategory(first); setRenameValue(primaryLabels[first] || first); setRenameOpen(value => !value) }} aria-expanded={renameOpen}>큰 범주 이름 수정</button><button className="secondary small" onClick={() => setExplorerOpen(value => !value)} aria-expanded={explorerOpen}>산호초 목록</button><button className="secondary small" onClick={() => setAnimationsOn(value => !value)} aria-pressed={animationsOn}>물고기 유영 {animationsOn ? '켜짐' : '꺼짐'}</button></div></div>
      {renameOpen && <form className="coral-primary-rename" onSubmit={savePrimaryName}><label>큰 범주<select value={renameCategory} onChange={event => { setRenameCategory(event.target.value); setRenameValue(primaryLabels[event.target.value] || event.target.value) }}>{fullLayout.zones.map(zone => <option key={zone.primary} value={zone.primary}>{primaryLabels[zone.primary] || zone.primary}</option>)}</select></label><label>표시 이름<input value={renameValue} maxLength={40} onChange={event => setRenameValue(event.target.value)} required /></label><button className="primary small" disabled={renameBusy || !renameCategory || !renameValue.trim()}>{renameBusy ? '저장 중…' : '저장'}</button><button type="button" className="secondary small" onClick={() => setRenameOpen(false)}>취소</button><small>자동 분류와 자료는 유지하고 지도 표시 이름을 변경합니다.</small></form>}{shownLayout.zones.length > 1 && <div className="coral-zone-nav" aria-label="대분류별 산호초"><button onClick={() => openTab({ kind: 'all' }, '전체 산호초')} className={activeTab.scope.kind === 'all' ? 'active' : ''}>전체</button>{shownLayout.zones.map(zone => <button key={zone.primary} onClick={() => openTab({ kind: 'primary', value: zone.primary }, primaryLabels[zone.primary] || zone.primary)}><span style={{ background: zone.color }} />{primaryLabels[zone.primary] || zone.primary} <em>{zone.reefCount}개 · {zone.documentCount}문서</em></button>)}</div>}
      {shownLayout.reefs.length ? <Reef2D layout={shownLayout} primaryLabels={primaryLabels} tabId={activeTab.id} camera={activeTab.camera} onCameraChange={camera => updateActive({ camera })} focusId={focusId} selectedDocumentId={currentDocumentId} selectedReefId={activeTab.selectedReefId} onDocument={selectDocument} onReef={selectReef} onReefContext={openReefContext} onFish={fishSelect} animationsOn={animationsOn} fullscreen={fullscreen || fullscreenFallback} onFullscreen={toggleFullscreen} /> : <div className="map-empty"><div className="empty-coral">🪸</div><h3>표시할 산호초가 없어요</h3><p>탭의 보기 조건이나 검색어를 확인해 주세요.</p></div>}
      {explorerOpen && <div className="coral-explorer-popover"><strong>산호초 목록</strong>{shownLayout.reefs.map(item => <button key={item.node.id} onClick={() => selectReef(item.node.id)}><span className="topic-mini" style={{ background: item.color }} />{item.node.primary_category && item.node.primary_category !== item.node.label ? `${primaryLabels[item.node.primary_category] || item.node.primary_category} / ` : ''}{item.node.display_label || item.node.label}<em>{item.branches.length}</em></button>)}<button onClick={() => openTab({ kind: 'all' }, '전체 산호초')}>전체 산호초 보기</button></div>}
      <div className="atlas-footer"><span>큰 범주는 학업·작업 등의 목적 · 산호초는 과목/프로젝트 · 가지는 해당 자료 · 물고기는 확인된 연관 관계</span></div>
    </div>{(currentDocumentId || reef) && <><div className="coral-resizer" role="separator" aria-label="산호초와 분석 패널 크기 조절" aria-orientation="vertical" tabIndex="0" onPointerDown={event => { event.currentTarget.setPointerCapture(event.pointerId); resize(event) }} onPointerMove={event => { if (event.currentTarget.hasPointerCapture(event.pointerId)) resize(event) }} onKeyDown={event => { if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') { event.preventDefault(); updateActive({ panelWidth: Math.max(25, Math.min(70, activeTab.panelWidth + (event.key === 'ArrowLeft' ? 5 : -5))), expanded: false }) } }} /><aside ref={analysisRef} className="atlas-aside coral-aside">{currentDocumentId ? <AnalysisPanel id={currentDocumentId} fallback={selectedNode} categories={categories} request={request} onClose={close} onRelated={selectDocument} onChanged={onChanged} notify={notify} activeTab={activeTab.analysisTab} onTabChange={analysisTab => updateActive({ analysisTab })} expanded={activeTab.expanded} onToggleExpand={() => updateActive({ expanded: !activeTab.expanded })} /> : <MergePanel reef={reef} request={request} onClose={close} onOpenTab={() => openTab({ kind: 'reef', value: reef.node.id }, reef.node.display_label || reef.node.label)} onRenamed={onChanged} onOpenDocument={selectDocument} onSaved={id => { onChanged(); selectDocument(id) }} notify={notify} />}</aside></>}</div>
    {reefContext && <div className="reef-context-menu" style={{ left: reefContext.x, top: reefContext.y }} onPointerDown={event => event.stopPropagation()}><button onClick={() => { const target = fullLayout.reefs.find(item => item.node.id === reefContext.id); openTab({ kind: 'reef', value: reefContext.id }, target?.node.display_label || target?.node.label || '산호초'); setReefContext(null) }}>새 탭으로 열기</button><button onClick={() => { selectReef(reefContext.id); setReefContext(null) }}>산호초 정보 보기</button></div>}
  </>
}
