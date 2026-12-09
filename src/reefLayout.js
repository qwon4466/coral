const PALETTE = ['#f2a99c', '#efc88e', '#b9d9c3', '#d9b8d5', '#8fd1d4', '#e8aebc']
const CATEGORY_COLORS = { 학업: '#87c9e8', 작업: '#f3b09b', 개인: '#c8dca7', 기타: '#cabddd' }
// 5 cm in CSS's reference pixel scale (96 px/in); visual size also depends on zoom.
const REEF_GAP = 96 / 2.54 * 5
const MIN_REEF_HALF_WIDTH = 120
const LABEL_HALF_WIDTH = 85
const PER_TIER = 3
const BRANCH_SPACING_X = 190
const BRANCH_SPACING_Y = 65
const CATEGORY_ORDER = ['학업', '작업', '개인', '기타']

const category = node => node.primary_category || node.category || node.label
const compareCategories = (a, b) => {
  const aIndex = CATEGORY_ORDER.indexOf(a), bIndex = CATEGORY_ORDER.indexOf(b)
  if (aIndex !== -1 || bIndex !== -1) return (aIndex === -1 ? CATEGORY_ORDER.length : aIndex) - (bIndex === -1 ? CATEGORY_ORDER.length : bIndex)
  return a.localeCompare(b, 'ko')
}
const documentOrder = (a, b) => (a.document_id || 0) - (b.document_id || 0) || a.id.localeCompare(b.id)
const slotKey = (reefId, label) => JSON.stringify([reefId, label])

function assignSlots(keys, previous) {
  const slots = { ...(previous || {}) }
  const used = new Set(Object.values(slots).filter(value => Number.isSafeInteger(value) && value >= 0))
  let next = 0
  for (const value of used) next = Math.max(next, value + 1)
  for (const key of keys) {
    if (Number.isSafeInteger(slots[key]) && slots[key] >= 0) continue
    while (used.has(next)) next++
    slots[key] = next
    used.add(next++)
  }
  return slots
}

export function assignReefAnchors(groups, previous = {}) {
  const sorted = [...groups].sort((a, b) => compareCategories(category(a.node), category(b.node)) || a.node.id.localeCompare(b.node.id))
  const areas = assignSlots([...new Set(sorted.map(group => category(group.node)))], previous.areas)
  const reefs = { ...(previous.reefs || {}) }
  const reefAreas = { ...(previous.reefAreas || {}) }
  for (const group of sorted) {
    const primary = category(group.node)
    if (reefAreas[group.node.id] && reefAreas[group.node.id] !== primary) delete reefs[group.node.id]
    reefAreas[group.node.id] = primary
  }
  for (const primary of Object.keys(areas)) {
    const ids = sorted.filter(group => category(group.node) === primary).map(group => group.node.id)
    if (!ids.length) continue
    const prior = Object.fromEntries(Object.entries(reefs).filter(([id, slot]) => reefAreas[id] === primary && Number.isSafeInteger(slot)))
    Object.assign(reefs, assignSlots(ids, prior))
  }
  const colonies = { ...(previous.colonies || {}) }
  for (const group of sorted) {
    const keys = [...group.colonies].map(colony => slotKey(group.node.id, colony.label))
    const existing = Object.fromEntries(Object.entries(colonies).filter(([key, value]) => {
      try { return JSON.parse(key)[0] === group.node.id && Number.isSafeInteger(value) } catch { return false }
    }))
    const assigned = assignSlots(keys, existing)
    Object.assign(colonies, assigned)
  }
  return { areas, reefs, reefAreas, colonies }
}

export function buildReefLayout(graph, filter = '', savedAnchors = {}) {
  const nodes = graph.nodes || []
  const documents = nodes.filter(node => node.type === 'document')
  const topics = nodes.filter(node => node.type === 'topic')
  const documentById = new Map(documents.map(node => [node.id, node]))
  const groups = new Map(topics.map(node => [node.id, { node, documents: [] }]))
  const membership = new Map(topics.map(node => [node.id, new Set()]))
  for (const edge of graph.edges || []) {
    if (edge.type && edge.type !== 'membership') continue
    const document = documentById.get(edge.from) || documentById.get(edge.to)
    const group = groups.get(edge.from) || groups.get(edge.to)
    if (document && group && !membership.get(group.node.id).has(document.id)) {
      membership.get(group.node.id).add(document.id)
      group.documents.push(document)
    }
  }
  const grouped = new Set([...groups.values()].flatMap(group => group.documents.map(node => node.id)))
  const unclassified = documents.filter(node => !grouped.has(node.id))
  if (unclassified.length) groups.set('topic:uncategorized', {
    node: { id: 'topic:uncategorized', type: 'topic', label: '미분류', count: unclassified.length }, documents: unclassified,
  })
  const allGroups = [...groups.values()].filter(group => group.documents.length)
  for (const group of allGroups) {
    group.documents.sort(documentOrder)
    const colonies = new Map()
    for (const document of group.documents) {
      const label = document.tertiary_category || document.topics?.[0] || '일반 자료'
      if (!colonies.has(label)) colonies.set(label, [])
      colonies.get(label).push(document)
    }
    group.colonies = [...colonies].map(([label, members]) => ({ label, members }))
  }
  const anchors = assignReefAnchors(allGroups, savedAnchors)
  // Fit neighboring reefs to their actual branch width, then leave a consistent gap.
  // Compute from all groups so filtering does not move the remaining reefs.
  const geometry = new Map()
  for (const primary of new Set(allGroups.map(group => category(group.node)))) {
    let right = 0
    const rowGroups = allGroups.filter(group => category(group.node) === primary)
      .sort((a, b) => anchors.reefs[a.node.id] - anchors.reefs[b.node.id])
    for (const group of rowGroups) {
      const widestTier = Math.max(1, ...group.colonies.map(colony => Math.min(PER_TIER, colony.members.length)))
      const halfWidth = Math.max(MIN_REEF_HALF_WIDTH, (widestTier - 1) * BRANCH_SPACING_X / 2 + LABEL_HALF_WIDTH)
      const baseX = right + halfWidth
      geometry.set(group.node.id, { baseX, halfWidth })
      right = baseX + halfWidth + REEF_GAP
    }
  }
  // Allocate the same expandable cell size to every reef, so neighboring reefs
  // and category rows remain separated even as any one reef grows.
  const maxRows = Math.max(1, ...allGroups.map(group => group.colonies.reduce(
    (total, colony) => total + Math.ceil(colony.members.length / PER_TIER), 0)))
  const cellHeight = Math.max(400, 210 + maxRows * BRANCH_SPACING_Y)
  const selected = allGroups.filter(group => {
    if (!filter) return true
    if (typeof filter === 'string') return category(group.node) === filter || group.node.label === filter
    if (filter.kind === 'all') return true
    if (filter.kind === 'primary') return category(group.node) === filter.value
    if (filter.kind === 'reef') return group.node.id === filter.value
    if (filter.kind === 'custom') return (filter.reefIds || []).includes(group.node.id)
    return true
  })
  const reefs = selected.map(group => {
    const slot = anchors.reefs[group.node.id]
    const col = slot, row = anchors.areas[category(group.node)]
    const { baseX, halfWidth } = geometry.get(group.node.id)
    const baseY = (row + 1) * cellHeight - 40
    let rowOffset = 0
    const colonies = [...group.colonies].sort((a, b) => anchors.colonies[slotKey(group.node.id, a.label)] - anchors.colonies[slotKey(group.node.id, b.label)]).map(colony => {
      const x = baseX
      const y = baseY - 95 - rowOffset * BRANCH_SPACING_Y
      const branches = colony.members.map((node, position) => {
        const tier = Math.floor(position / PER_TIER), withinTier = position % PER_TIER
        const count = Math.min(PER_TIER, colony.members.length - tier * PER_TIER)
        return { node, x: x + (withinTier - (count - 1) / 2) * BRANCH_SPACING_X,
          y: y - 42 - tier * BRANCH_SPACING_Y, tier, position, colony: colony.label }
      })
      rowOffset += Math.ceil(colony.members.length / PER_TIER)
      return { ...colony, x, y, branches }
    })
    const allBranches = colonies.flatMap(colony => colony.branches)
    const hash = [...group.node.id].reduce((value, char) => (value * 31 + char.charCodeAt(0)) >>> 0, 0)
    return { node: group.node, row, col, baseX, baseY, halfWidth, colonies, branches: allBranches,
      growth: Math.min(1, Math.log1p(group.documents.length) / 5),
      topY: Math.min(baseY - 85, ...allBranches.map(branch => branch.y - 20)),
      color: PALETTE[hash % PALETTE.length], zoneColor: CATEGORY_COLORS[category(group.node)] || '#8fd1d4' }
  })
  const branchById = new Map(reefs.flatMap(reef => reef.branches.map(branch => [branch.node.id, { ...branch, reefId: reef.node.id }])))
  const relations = (graph.edges || []).filter(edge => edge.type === 'relation' && edge.score >= .36)
    .map(edge => ({ ...edge, fromBranch: branchById.get(edge.from), toBranch: branchById.get(edge.to) }))
    .filter(edge => edge.fromBranch && edge.toBranch).sort((a, b) => b.score - a.score)
  const zoneMap = new Map()
  for (const reef of reefs) {
    const primary = category(reef.node)
    if (!zoneMap.has(primary)) zoneMap.set(primary, { primary, reefCount: 0, documentCount: 0, color: reef.zoneColor,
      minX: reef.baseX - reef.halfWidth, maxX: reef.baseX + reef.halfWidth, labelY: reef.baseY - cellHeight + 18 })
    const zone = zoneMap.get(primary)
    zone.reefCount++
    zone.documentCount += reef.branches.length
    zone.minX = Math.min(zone.minX, reef.baseX - reef.halfWidth)
    zone.maxX = Math.max(zone.maxX, reef.baseX + reef.halfWidth)
  }
  const occupied = reefs.map(reef => ({ minX: reef.baseX - reef.halfWidth, maxX: reef.baseX + reef.halfWidth,
    minY: Math.min(reef.baseY - cellHeight + 35, reef.topY - 35), maxY: reef.baseY + 75 }))
  const bounds = occupied.length ? {
    minX: Math.min(...occupied.map(item => item.minX)), maxX: Math.max(...occupied.map(item => item.maxX)),
    minY: Math.min(...occupied.map(item => item.minY), ...[...zoneMap.values()].map(zone => zone.labelY - 25)), maxY: Math.max(...occupied.map(item => item.maxY)),
  } : { minX: 0, maxX: MIN_REEF_HALF_WIDTH * 2, minY: 0, maxY: cellHeight }
  return { reefs, relations, zones: [...zoneMap.values()], anchors, bounds,
    width: Math.max(MIN_REEF_HALF_WIDTH * 2, bounds.maxX - bounds.minX), height: Math.max(cellHeight, bounds.maxY - bounds.minY),
    documentCount: new Set(reefs.flatMap(reef => reef.branches.map(branch => branch.node.id))).size }
}
