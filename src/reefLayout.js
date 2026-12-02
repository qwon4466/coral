const PALETTE = ['#f2a99c', '#efc88e', '#b9d9c3', '#d9b8d5', '#8fd1d4', '#e8aebc']
const CELL_WIDTH = 430
const PER_TIER = 8

export function buildReefLayout(graph, activeTopic = '') {
  const nodes = graph.nodes || []
  const documents = nodes.filter(node => node.type === 'document')
  const topics = nodes.filter(node => node.type === 'topic')
  const documentById = new Map(documents.map(node => [node.id, node]))
  const groups = new Map(topics.map(node => [node.id, { node, documents: [] }]))
  for (const edge of graph.edges || []) {
    if (edge.type === 'relation' || edge.type === 'subtopic') continue
    const document = documentById.get(edge.from) || documentById.get(edge.to)
    const group = groups.get(edge.from) || groups.get(edge.to)
    if (document && group && !group.documents.some(item => item.id === document.id)) group.documents.push(document)
  }
  const grouped = new Set([...groups.values()].flatMap(group => group.documents.map(node => node.id)))
  const unclassified = documents.filter(node => !grouped.has(node.id))
  if (unclassified.length) groups.set('topic:uncategorized', {
    node: { id: 'topic:uncategorized', type: 'topic', label: '미분류', count: unclassified.length }, documents: unclassified,
  })
  const entries = [...groups.values()].filter(group => !activeTopic ||
    (group.node.primary_category || group.node.category || group.node.label) === activeTopic || group.node.label === activeTopic)
  const columns = Math.min(3, Math.max(1, Math.ceil(Math.sqrt(entries.length))))
  const coloniesFor = group => {
    const colonies = new Map()
    for (const document of group.documents) {
      const topic = document.topics?.[0] || '일반 자료'
      if (!colonies.has(topic)) colonies.set(topic, [])
      colonies.get(topic).push(document)
    }
    return [...colonies].map(([label, members]) => ({ label, members, tiers: Math.max(1, Math.ceil(members.length / PER_TIER)) }))
  }
  const prepared = entries.map(group => ({ ...group, colonies: coloniesFor(group) }))
  const byPrimary = new Map()
  for (const group of prepared) {
    const primary = group.node.primary_category || group.node.category || group.node.label
    if (!byPrimary.has(primary)) byPrimary.set(primary, [])
    byPrimary.get(primary).push(group)
  }
  const rowHeights = [], placements = [], zones = []
  for (const [primary, items] of byPrimary) {
    const start = rowHeights.reduce((sum, value) => sum + value, 0)
    for (let offset = 0; offset < items.length; offset += columns) {
      const slice = items.slice(offset, offset + columns)
      const row = rowHeights.length
      rowHeights.push(Math.max(300, ...slice.map(group =>
        145 + group.colonies.reduce((sum, colony) => sum + colony.tiers * 68 + 54, 0))))
      slice.forEach((group, col) => placements.push({ group, row, col }))
    }
    zones.push({ primary, y: start, height: rowHeights.reduce((sum, value) => sum + value, 0) - start })
  }
  const reefs = placements.map(({ group, row, col }, index) => {
    const baseX = col * CELL_WIDTH + CELL_WIDTH / 2
    const baseY = rowHeights.slice(0, row + 1).reduce((sum, value) => sum + value, 0) - 55
    let offsetY = 0
    const colonies = group.colonies.map((colony, colonyIndex) => {
      const centerX = baseX + (colonyIndex % 2 ? 34 : -34)
      const centerY = baseY - 80 - offsetY
      const branches = colony.members.map((node, position) => {
        const tier = Math.floor(position / PER_TIER), slot = position % PER_TIER
        const tierSize = Math.min(PER_TIER, colony.members.length - tier * PER_TIER)
        return { node, x: baseX + (slot - (tierSize - 1) / 2) * 43,
          y: centerY - 42 - tier * 68 - (slot % 2) * 12, tier, position, colony: colony.label }
      })
      offsetY += colony.tiers * 68 + 54
      return { ...colony, x: centerX, y: centerY, branches }
    })
    return { node: group.node, row, col, baseX, baseY, colonies,
      branches: colonies.flatMap(colony => colony.branches), growth: Math.min(1, Math.log1p(group.documents.length) / 5),
      topY: baseY - 85 - offsetY, color: PALETTE[index % PALETTE.length] }
  })
  const branchById = new Map(reefs.flatMap(reef => reef.branches.map(branch => [branch.node.id, { ...branch, reefId: reef.node.id }])))
  const relations = (graph.edges || []).filter(edge => edge.type === 'relation' && edge.score >= 0.36)
    .map(edge => ({ ...edge, fromBranch: branchById.get(edge.from), toBranch: branchById.get(edge.to) }))
    .filter(edge => edge.fromBranch && edge.toBranch).sort((a, b) => b.score - a.score)
  return { reefs, relations, zones, columns, width: columns * CELL_WIDTH,
    height: Math.max(300, rowHeights.reduce((sum, value) => sum + value, 0)),
    documentCount: new Set(reefs.flatMap(reef => reef.branches.map(branch => branch.node.id))).size }
}
