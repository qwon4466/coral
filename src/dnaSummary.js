// Keep source excerpts intact: these are evidence, not model-generated claims.
export function groupDnaEvidence(items = []) {
  const seen = new Set()
  const result = { new: [], similar: [] }
  for (const item of items) {
    const group = item.kind === 'new' ? 'new' : ['duplicate', 'supplement'].includes(item.kind) ? 'similar' : null
    if (!group || typeof item.text !== 'string' || !item.text.trim()) continue
    const key = `${group}\u0000${item.text.trim()}\u0000${item.source_id || ''}`
    if (seen.has(key)) continue
    seen.add(key)
    result[group].push(item)
  }
  return result
}
