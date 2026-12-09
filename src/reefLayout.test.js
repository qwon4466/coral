import assert from 'node:assert/strict'
import test from 'node:test'
import { buildReefLayout } from './reefLayout.js'

test('colonies use separate rows and centered branches', () => {
  const docs = ['a', 'b', 'c'].map((kind, i) => ({ id: `doc:${i}`, document_id: i + 1, type: 'document', tertiary_category: kind }))
  const graph = { nodes: [{ id: 'topic:1', type: 'topic', label: '학업' }, ...docs], edges: docs.map(doc => ({ from: doc.id, to: 'topic:1', type: 'membership' })) }
  const reef = buildReefLayout(graph).reefs[0]
  assert.deepEqual(reef.colonies.map(item => item.x - reef.baseX), [0, 0, 0])
  assert.equal(new Set(reef.branches.map(item => item.y)).size, 3)
})

test('large reefs reserve enough room for each document and neighboring reef', () => {
  const docs = Array.from({ length: 30 }, (_, i) => ({ id: `doc:${i}`, document_id: i + 1, type: 'document', tertiary_category: `group:${i % 4}` }))
  const graph = { nodes: [{ id: 'topic:a', type: 'topic', label: '학업' }, { id: 'topic:b', type: 'topic', label: '작업' }, ...docs],
    edges: docs.map(doc => ({ from: doc.id, to: 'topic:a', type: 'membership' })) }
  const layout = buildReefLayout(graph)
  const reef = layout.reefs[0]
  for (let i = 0; i < reef.branches.length; i++) for (let j = i + 1; j < reef.branches.length; j++) {
    const a = reef.branches[i], b = reef.branches[j]
    assert.ok(Math.abs(a.x - b.x) >= 190 || Math.abs(a.y - b.y) >= 65)
  }
  assert.ok(reef.branches.every(branch => branch.x >= layout.bounds.minX && branch.x <= layout.bounds.maxX && branch.y >= layout.bounds.minY))
})

test('each category becomes a reef and every document becomes a selectable branch', () => {
  const graph = {
    nodes: [
      { id: 'topic:design', type: 'topic', label: '디자인' },
      { id: 'topic:school', type: 'topic', label: '학교' },
      { id: 'doc:1', type: 'document', label: '브랜드 사례' },
      { id: 'doc:2', type: 'document', label: '과제' },
      { id: 'doc:3', type: 'document', label: '태그 없는 메모' },
    ],
    edges: [
      { from: 'doc:1', to: 'topic:design' },
      { from: 'doc:2', to: 'topic:school' },
    ],
  }
  const layout = buildReefLayout(graph)
  assert.equal(layout.reefs.length, 3)
  assert.equal(layout.documentCount, 3)
  assert.deepEqual(new Set(layout.reefs.find(reef => reef.node.label === '학교').branches.map(branch => branch.node.id)), new Set(['doc:2']))
  assert.deepEqual(layout.reefs.find(reef => reef.node.label === '미분류').branches.map(branch => branch.node.id), ['doc:3'])
  assert.equal(buildReefLayout(graph, '디자인').reefs.length, 1)
})

test('reef growth, colonies, relation endpoints and spacing follow real graph changes', () => {
  const docs = Array.from({ length: 26 }, (_, index) => ({ id: `doc:${index + 1}`, document_id: index + 1,
    type: 'document', label: `문서 ${index + 1}`, category: index < 18 ? '학업' : '작업',
    topics: [index % 2 ? '과제' : '논문', '중복 태그'] }))
  const graph = { nodes: [{ id: 'topic:학업', type: 'topic', label: '학업' },
    { id: 'topic:작업', type: 'topic', label: '작업' }, ...docs],
  edges: [...docs.flatMap(doc => [{ from: doc.id, to: `topic:${doc.category}`, type: 'membership' },
    { from: doc.id, to: `topic:${doc.category}`, type: 'membership' }]),
    { from: 'doc:1', to: 'doc:25', type: 'relation', score: .78, common: ['보고서'] }] }
  const layout = buildReefLayout(graph)
  assert.equal(layout.documentCount, 26)
  assert.equal(layout.reefs[0].branches.length, 18)
  assert.equal(layout.reefs[0].colonies.length, 2)
  assert.ok(layout.reefs[0].baseX !== layout.reefs[1].baseX || layout.reefs[0].baseY !== layout.reefs[1].baseY)
  assert.equal(layout.zones.length, 2)
  assert.equal(layout.relations.length, 1)
  assert.equal(layout.relations[0].fromBranch.node.id, 'doc:1')
  const afterDelete = buildReefLayout({ ...graph, nodes: graph.nodes.filter(node => node.id !== 'doc:1'),
    edges: graph.edges.filter(edge => edge.from !== 'doc:1') })
  assert.equal(afterDelete.documentCount, 25)
  assert.equal(afterDelete.relations.length, 0)
})

test('saved reef and colony slots remain fixed across refresh, growth and filtering', () => {
  const first = { nodes: [
    { id: 'topic:work:PRISM', type: 'topic', label: 'PRISM', primary_category: '작업' },
    { id: 'topic:school:Network', type: 'topic', label: 'Network', primary_category: '학업' },
    { id: 'doc:1', document_id: 1, type: 'document', label: '계획서', tertiary_category: '계획서' },
    { id: 'doc:2', document_id: 2, type: 'document', label: '강의자료', tertiary_category: '강의자료' },
  ], edges: [
    { from: 'doc:1', to: 'topic:work:PRISM', type: 'membership' },
    { from: 'doc:2', to: 'topic:school:Network', type: 'membership' },
  ] }
  const before = buildReefLayout(first)
  const next = { nodes: [
    { id: 'topic:work:ARGUS', type: 'topic', label: 'ARGUS', primary_category: '작업' },
    ...first.nodes.slice().reverse(),
    { id: 'doc:3', document_id: 3, type: 'document', label: '새 계획서', tertiary_category: '계획서' },
    { id: 'doc:4', document_id: 4, type: 'document', label: '새 보고서', tertiary_category: '결과보고서' },
  ], edges: [...first.edges,
    { from: 'doc:3', to: 'topic:work:PRISM', type: 'membership' },
    { from: 'doc:4', to: 'topic:work:ARGUS', type: 'membership' },
  ] }
  const after = buildReefLayout(next, '', before.anchors)
  for (const oldReef of before.reefs) {
    const newReef = after.reefs.find(reef => reef.node.id === oldReef.node.id)
    assert.deepEqual([newReef.col, newReef.row, newReef.color],
      [oldReef.col, oldReef.row, oldReef.color])
    assert.deepEqual(new Set(oldReef.branches.map(item => item.node.id)),
      new Set(newReef.branches.filter(item => oldReef.branches.some(old => old.node.id === item.node.id)).map(item => item.node.id)))
  }
  assert.equal(new Set(after.reefs.map(reef => `${reef.baseX}:${reef.baseY}`)).size, 3)
  const filtered = buildReefLayout(next, { kind: 'reef', value: 'topic:work:PRISM' }, after.anchors)
  assert.equal(filtered.reefs.length, 1)
  assert.deepEqual([filtered.reefs[0].baseX, filtered.reefs[0].baseY],
    [after.reefs.find(reef => reef.node.label === 'PRISM').baseX,
      after.reefs.find(reef => reef.node.label === 'PRISM').baseY])
})

test('neighboring reefs keep a consistent 5 cm reference gap as documents grow', () => {
  const nodes = [
    { id: 'a', type: 'topic', label: '보안', primary_category: '학업' },
    { id: 'b', type: 'topic', label: '프로그래밍', primary_category: '학업' },
    ...Array.from({ length: 4 }, (_, i) => ({ id: `doc:${i}`, document_id: i + 1, type: 'document', tertiary_category: '강의자료' })),
  ]
  const graph = { nodes, edges: [
    { from: 'doc:0', to: 'a', type: 'membership' },
    ...[1, 2, 3].map(i => ({ from: `doc:${i}`, to: 'b', type: 'membership' })),
  ] }
  const layout = buildReefLayout(graph)
  const [left, right] = [...layout.reefs].sort((a, b) => a.baseX - b.baseX)
  const gap = (right.baseX - right.halfWidth) - (left.baseX + left.halfWidth)
  assert.ok(Math.abs(gap - 96 / 2.54 * 5) < 0.001)
  assert.ok(right.branches.every(branch => branch.x - 85 > left.baseX + left.halfWidth))
  const filtered = buildReefLayout(graph, { kind: 'reef', value: 'b' }, layout.anchors)
  assert.equal(filtered.reefs[0].baseX, right.baseX)
})

test('one primary category groups multiple course reefs and their documents', () => {
  const graph = { nodes: [
    { id: 'topic:학업:네트워크 보안', type: 'topic', label: '네트워크 보안', primary_category: '학업' },
    { id: 'topic:학업:AI 윤리', type: 'topic', label: 'AI 윤리', primary_category: '학업' },
    { id: 'topic:작업:ARGUS', type: 'topic', label: 'ARGUS', primary_category: '작업' },
    { id: 'doc:1', document_id: 1, type: 'document', label: '네트워크 1주차', tertiary_category: '강의자료' },
    { id: 'doc:2', document_id: 2, type: 'document', label: '네트워크 2주차', tertiary_category: '강의자료' },
    { id: 'doc:3', document_id: 3, type: 'document', label: 'AI 윤리 개요', tertiary_category: '강의자료' },
    { id: 'doc:4', document_id: 4, type: 'document', label: '결과보고서', tertiary_category: '보고서' },
  ], edges: [
    { from: 'doc:1', to: 'topic:학업:네트워크 보안', type: 'membership' },
    { from: 'doc:2', to: 'topic:학업:네트워크 보안', type: 'membership' },
    { from: 'doc:3', to: 'topic:학업:AI 윤리', type: 'membership' },
    { from: 'doc:4', to: 'topic:작업:ARGUS', type: 'membership' },
  ] }
  const layout = buildReefLayout(graph)
  const academic = layout.zones.find(zone => zone.primary === '학업')
  const courses = layout.reefs.filter(reef => reef.node.primary_category === '학업')
  assert.equal(academic.reefCount, 2)
  assert.equal(academic.documentCount, 3)
  assert.equal(layout.zones[0].primary, '학업')
  assert.equal(courses.length, 2)
  assert.equal(courses[0].row, 0)
  assert.equal(courses[0].row, courses[1].row)
  assert.notEqual(courses[0].baseX, courses[1].baseX)
  assert.notEqual(courses[0].row, layout.reefs.find(reef => reef.node.label === 'ARGUS').row)
  assert.deepEqual(new Set(courses.flatMap(reef => reef.branches.map(branch => branch.node.id))), new Set(['doc:1', 'doc:2', 'doc:3']))
  const withoutAi = { ...graph, nodes: graph.nodes.filter(node => !['topic:학업:AI 윤리', 'doc:3'].includes(node.id)),
    edges: graph.edges.filter(edge => edge.from !== 'doc:3') }
  const deleted = buildReefLayout(withoutAi, '', layout.anchors)
  const withNewCourse = { ...withoutAi, nodes: [...withoutAi.nodes,
    { id: 'topic:학업:영어', type: 'topic', label: '영어', primary_category: '학업' },
    { id: 'doc:5', document_id: 5, type: 'document', label: '영어 1주차' }],
  edges: [...withoutAi.edges, { from: 'doc:5', to: 'topic:학업:영어', type: 'membership' }] }
  const added = buildReefLayout(withNewCourse, '', deleted.anchors)
  const restored = buildReefLayout({ ...graph, nodes: [...graph.nodes, ...withNewCourse.nodes.slice(-2)],
    edges: [...graph.edges, ...withNewCourse.edges.slice(-1)] }, '', added.anchors)
  assert.equal(new Set(restored.reefs.filter(reef => reef.row === 0).map(reef => reef.col)).size, 3)
})
