import { useEffect, useRef, useState } from 'react'

export default function ReefTabs({ state, reefs, zones, primaryLabels = {}, onActivate, onOpen, onClose, onReorder, onRename,
  onPin, onCloseOthers, onCloseRight }) {
  const [adding, setAdding] = useState(false)
  const [kind, setKind] = useState('all')
  const [primary, setPrimary] = useState('')
  const [reefId, setReefId] = useState('')
  const [customName, setCustomName] = useState('')
  const [customIds, setCustomIds] = useState([])
  const [context, setContext] = useState(null)
  const [renaming, setRenaming] = useState('')
  const [nameDraft, setNameDraft] = useState('')
  const dragId = useRef(null)
  const bar = useRef(null)
  useEffect(() => {
    const close = event => { if (!bar.current?.contains(event.target)) { setAdding(false); setContext(null) } }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [])
  const open = () => {
    if (kind === 'all') onActivate('all')
    if (kind === 'primary' && (primary || zones[0])) {
      const name = primary || zones[0].primary
      onOpen({ kind: 'primary', value: name }, primaryLabels[name] || name)
    }
    if (kind === 'reef' && (reefId || reefs[0])) {
      const selected = reefs.find(item => item.node.id === reefId) || reefs[0]
      onOpen({ kind: 'reef', value: selected.node.id }, selected.node.display_label || selected.node.label)
    }
    if (kind === 'custom' && customIds.length && customName.trim()) {
      onOpen({ kind: 'custom', reefIds: customIds }, customName.trim(), `custom:${crypto.randomUUID()}`)
      setCustomIds([]); setCustomName('')
    }
    setAdding(false)
  }
  const rename = id => { const name = nameDraft.trim(); if (name) onRename(id, name); setRenaming('') }
  return <div className="reef-tabs-shell" ref={bar}>
    <div className="reef-tab-bar" role="tablist" aria-label="산호초 보기 탭">
      {state.tabs.map(tab => <div key={tab.id} className={`reef-tab ${state.activeId === tab.id ? 'active' : ''} ${tab.pinned ? 'pinned' : ''}`}
        draggable={tab.id !== 'all'} onDragStart={event => { dragId.current = tab.id; event.dataTransfer.effectAllowed = 'move' }}
        onDragOver={event => { if (dragId.current) event.preventDefault() }} onDrop={event => { event.preventDefault(); onReorder(dragId.current, tab.id); dragId.current = null }}
        onDragEnd={() => { dragId.current = null }}
        onContextMenu={event => { event.preventDefault(); setAdding(false); setContext({ id: tab.id, x: event.clientX - bar.current.getBoundingClientRect().left }) }}>
        {renaming === tab.id ? <input autoFocus aria-label="탭 이름" value={nameDraft} onChange={event => setNameDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter') rename(tab.id); if (event.key === 'Escape') setRenaming('') }} onBlur={() => rename(tab.id)} /> : <button role="tab" aria-selected={state.activeId === tab.id} title={tab.name} onClick={() => onActivate(tab.id)} onDoubleClick={() => { if (tab.id !== 'all') { setRenaming(tab.id); setNameDraft(tab.name) } }}>{tab.pinned && tab.id !== 'all' && <span aria-hidden="true">📌 </span>}{tab.scope.kind === 'primary' ? (primaryLabels[tab.scope.value] || tab.scope.value) : tab.scope.kind === 'reef' ? (reefs.find(item => item.node.id === tab.scope.value)?.node.display_label || tab.name) : tab.name}</button>}
        {tab.id !== 'all' && !tab.pinned && <button className="reef-tab-close" onClick={() => onClose(tab.id)} aria-label={`${tab.name} 탭 닫기`}>×</button>}
      </div>)}
      <button className="reef-tab-add" aria-label="새 산호초 탭 추가" aria-expanded={adding} onClick={() => { setAdding(value => !value); setContext(null) }}>+</button>
    </div>
    {adding && <div className="reef-tab-popover"><strong>새 산호초 탭</strong><label>보기 종류<select value={kind} onChange={event => setKind(event.target.value)}><option value="all">전체 산호초</option><option value="primary">대분류</option><option value="reef">과목·프로젝트·산호초</option><option value="custom">사용자 지정 보기</option></select></label>
      {kind === 'primary' && <label>대분류<select value={primary} onChange={event => setPrimary(event.target.value)}>{zones.map(zone => <option key={zone.primary} value={zone.primary}>{primaryLabels[zone.primary] || zone.primary} · 산호초 {zone.reefCount}개</option>)}</select></label>}
      {kind === 'reef' && <label>산호초<select value={reefId} onChange={event => setReefId(event.target.value)}>{reefs.map(reef => <option key={reef.node.id} value={reef.node.id}>{primaryLabels[reef.node.primary_category || reef.node.category] || reef.node.primary_category || reef.node.category} / {reef.node.display_label || reef.node.label}</option>)}</select></label>}
      {kind === 'custom' && <><label>탭 이름<input value={customName} maxLength={60} onChange={event => setCustomName(event.target.value)} placeholder="예: 이번 학기 자료" /></label><div className="reef-tab-choices">{reefs.map(reef => <label key={reef.node.id}><input type="checkbox" checked={customIds.includes(reef.node.id)} onChange={event => setCustomIds(current => event.target.checked ? [...current, reef.node.id] : current.filter(id => id !== reef.node.id))} />{reef.node.display_label || reef.node.label}</label>)}</div></>}
      <button className="primary small" disabled={(kind === 'primary' && !zones.length) || (kind === 'reef' && !reefs.length) || (kind === 'custom' && (!customName.trim() || !customIds.length))} onClick={open}>탭 열기</button></div>}
    {context && <div className="reef-tab-context" style={{ left: Math.max(8, Math.min(context.x, (bar.current?.clientWidth || 300) - 190)) }}><button disabled={context.id === 'all'} onClick={() => { const tab = state.tabs.find(item => item.id === context.id); setNameDraft(tab?.name || ''); setRenaming(context.id); setContext(null) }}>이름 변경</button><button disabled={context.id === 'all'} onClick={() => { onPin(context.id); setContext(null) }}>{state.tabs.find(tab => tab.id === context.id)?.pinned ? '고정 해제' : '탭 고정'}</button><button onClick={() => { onCloseOthers(context.id); setContext(null) }}>다른 탭 모두 닫기</button><button onClick={() => { onCloseRight(context.id); setContext(null) }}>오른쪽 탭 모두 닫기</button>{context.id !== 'all' && <button onClick={() => { onClose(context.id); setContext(null) }}>탭 닫기</button>}</div>}
  </div>
}
