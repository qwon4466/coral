export function openShare(documents, title) {
  window.dispatchEvent(new CustomEvent('coral:share', { detail: { documents, title } }))
}

