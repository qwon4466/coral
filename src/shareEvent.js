export function openShare(documents, title) {
  window.dispatchEvent(new CustomEvent('coral:share', { detail: { documents, title } }))
}

export function openCompare(reefId) {
  window.dispatchEvent(new CustomEvent('coral:compare', { detail: reefId }))
}
