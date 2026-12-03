const ALL = { id: 'all', name: '전체 산호초', scope: { kind: 'all' }, pinned: true,
  camera: null, selectedDocumentId: null, selectedReefId: null, analysisTab: 'summary', panelWidth: 35, expanded: false, search: '' }

export const initialReefTabs = () => ({ activeId: 'all', tabs: [{ ...ALL, scope: { ...ALL.scope } }] })

export function restoreReefTabs(raw) {
  try {
    const saved = JSON.parse(raw)
    if (!Array.isArray(saved.tabs)) return initialReefTabs()
    const seen = new Set(['all'])
    const savedAll = saved.tabs.find(tab => tab?.id === 'all')
    const allCamera = savedAll?.camera && ['x', 'y', 'w', 'h'].every(key => Number.isFinite(savedAll.camera[key])) && savedAll.camera.w > 0 && savedAll.camera.h > 0 ? savedAll.camera : null
    const tabs = [{ ...ALL, scope: { ...ALL.scope }, camera: allCamera,
      selectedDocumentId: Number.isSafeInteger(savedAll?.selectedDocumentId) ? savedAll.selectedDocumentId : null,
      selectedReefId: typeof savedAll?.selectedReefId === 'string' ? savedAll.selectedReefId : null,
      analysisTab: ['summary', 'words', 'related', 'classification'].includes(savedAll?.analysisTab) ? savedAll.analysisTab : 'summary',
      panelWidth: Number.isFinite(savedAll?.panelWidth) ? Math.max(25, Math.min(70, savedAll.panelWidth)) : 35,
      expanded: !!savedAll?.expanded, search: String(savedAll?.search || '').slice(0, 100) }]
    for (const tab of saved.tabs) {
      if (tab.id === 'all' || typeof tab.id !== 'string' || seen.has(tab.id) || !['primary', 'reef', 'custom'].includes(tab.scope?.kind)) continue
      seen.add(tab.id)
      const camera = tab.camera && ['x', 'y', 'w', 'h'].every(key => Number.isFinite(tab.camera[key])) && tab.camera.w > 0 && tab.camera.h > 0 ? tab.camera : null
      tabs.push({ id: tab.id, name: String(tab.name || '산호초').slice(0, 60),
        scope: { kind: tab.scope.kind, value: String(tab.scope.value || ''), reefIds: Array.isArray(tab.scope.reefIds) ? tab.scope.reefIds.filter(value => typeof value === 'string').slice(0, 200) : [] },
        pinned: !!tab.pinned, camera, selectedDocumentId: Number.isSafeInteger(tab.selectedDocumentId) ? tab.selectedDocumentId : null,
        selectedReefId: typeof tab.selectedReefId === 'string' ? tab.selectedReefId : null,
        analysisTab: ['summary', 'words', 'related', 'classification'].includes(tab.analysisTab) ? tab.analysisTab : 'summary',
        panelWidth: Number.isFinite(tab.panelWidth) ? Math.max(25, Math.min(70, tab.panelWidth)) : 35,
        expanded: !!tab.expanded, search: String(tab.search || '').slice(0, 100) })
    }
    return { tabs, activeId: tabs.some(tab => tab.id === saved.activeId) ? saved.activeId : 'all' }
  } catch { return initialReefTabs() }
}

export function openReefTab(state, scope, name, customId) {
  const existing = scope.kind !== 'custom' && state.tabs.find(tab => tab.scope.kind === scope.kind && tab.scope.value === scope.value)
  if (existing) return { ...state, activeId: existing.id }
  const id = scope.kind === 'all' ? 'all' : scope.kind === 'custom' ? customId : `${scope.kind}:${scope.value}`
  if (!id) return state
  return { activeId: id, tabs: [...state.tabs, { ...ALL, id, name: String(name || '산호초').slice(0, 60),
    scope: { ...scope }, pinned: false }] }
}

export function updateReefTab(state, id, patch) {
  return { ...state, tabs: state.tabs.map(tab => tab.id === id ? { ...tab, ...patch } : tab) }
}

export function closeReefTab(state, id) {
  if (id === 'all') return state
  const index = state.tabs.findIndex(tab => tab.id === id)
  if (index < 0) return state
  const tabs = state.tabs.filter(tab => tab.id !== id)
  const activeId = state.activeId === id ? tabs[Math.max(0, index - 1)]?.id || 'all' : state.activeId
  return { tabs, activeId }
}

export function reorderReefTab(state, fromId, toId) {
  if (fromId === 'all' || toId === 'all' || fromId === toId) return state
  const tabs = [...state.tabs], from = tabs.findIndex(tab => tab.id === fromId), to = tabs.findIndex(tab => tab.id === toId)
  if (from < 0 || to < 0) return state
  tabs.splice(to, 0, tabs.splice(from, 1)[0])
  return { ...state, tabs }
}

export function closeOtherReefTabs(state, id) {
  const tabs = state.tabs.filter(tab => tab.id === 'all' || tab.id === id || tab.pinned)
  return { tabs, activeId: tabs.some(tab => tab.id === state.activeId) ? state.activeId : id }
}

export function closeRightReefTabs(state, id) {
  const index = state.tabs.findIndex(tab => tab.id === id)
  if (index < 0) return state
  const tabs = state.tabs.filter((tab, position) => position <= index || tab.pinned)
  return { tabs, activeId: tabs.some(tab => tab.id === state.activeId) ? state.activeId : id }
}
