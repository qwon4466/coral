import assert from 'node:assert/strict'
import test from 'node:test'
import { initialReefTabs, restoreReefTabs, openReefTab, updateReefTab, closeReefTab,
  reorderReefTab, closeOtherReefTabs, closeRightReefTabs } from './reefTabs.js'

test('tabs preserve independent camera, document and analysis state after reload', () => {
  let state = initialReefTabs()
  state = updateReefTab(state, 'all', { camera: { x: 9, y: 8, w: 1000, h: 600 }, selectedDocumentId: 8, search: '보안' })
  state = openReefTab(state, { kind: 'reef', value: 'topic:work:PRISM' }, 'PRISM')
  state = updateReefTab(state, state.activeId, { camera: { x: 100, y: 200, w: 900, h: 500 },
    selectedDocumentId: 7, analysisTab: 'words', panelWidth: 42 })
  state = openReefTab(state, { kind: 'primary', value: '학업' }, '학업')
  state = updateReefTab(state, state.activeId, { selectedDocumentId: 3, analysisTab: 'related' })
  const restored = restoreReefTabs(JSON.stringify(state))
  assert.equal(restored.activeId, 'primary:학업')
  assert.equal(restored.tabs[0].selectedDocumentId, 8)
  assert.equal(restored.tabs[0].search, '보안')
  assert.equal(restored.tabs[0].camera.x, 9)
  assert.deepEqual(restored.tabs[1].camera, { x: 100, y: 200, w: 900, h: 500 })
  assert.equal(restored.tabs[1].analysisTab, 'words')
  assert.equal(restored.tabs[2].selectedDocumentId, 3)
  assert.equal(openReefTab(restored, { kind: 'reef', value: 'topic:work:PRISM' }, 'PRISM').tabs.length, 3)
})

test('all tab is permanent and tab management never changes reef data', () => {
  let state = initialReefTabs()
  state = openReefTab(state, { kind: 'reef', value: 'topic:A' }, 'A')
  state = openReefTab(state, { kind: 'reef', value: 'topic:B' }, 'B')
  state = openReefTab(state, { kind: 'custom', reefIds: ['topic:A', 'topic:B'] }, '함께 보기', 'custom:1')
  state = reorderReefTab(state, 'custom:1', 'reef:topic:A')
  assert.deepEqual(state.tabs.map(tab => tab.id), ['all', 'custom:1', 'reef:topic:A', 'reef:topic:B'])
  state = updateReefTab(state, 'reef:topic:A', { pinned: true, name: 'A 자료' })
  state = closeRightReefTabs(state, 'custom:1')
  assert.deepEqual(state.tabs.map(tab => tab.id), ['all', 'custom:1', 'reef:topic:A'])
  state = closeOtherReefTabs(state, 'custom:1')
  assert.deepEqual(state.tabs.map(tab => tab.id), ['all', 'custom:1', 'reef:topic:A'])
  state = closeReefTab(state, 'all')
  assert.equal(state.tabs.length, 3)
  state = closeReefTab(state, 'custom:1')
  assert.equal(state.activeId, 'all')
})
