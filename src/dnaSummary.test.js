import test from 'node:test'
import assert from 'node:assert/strict'
import { groupDnaEvidence } from './dnaSummary.js'

test('DNA summary keeps new and similar excerpts with their source evidence', () => {
  const items = [
    { kind: 'new', text: '새 내용입니다', locator: '1쪽' },
    { kind: 'duplicate', text: '공통 설명입니다', source_id: 4, source_text: '기존 문서 설명', source_locator: '2쪽' },
    { kind: 'supplement', text: '추가 설명입니다', source_id: 5 },
    { kind: 'potential_conflict', text: '수치 차이' },
  ]
  const grouped = groupDnaEvidence(items)
  assert.deepEqual(grouped.new, [items[0]])
  assert.deepEqual(grouped.similar, [items[1], items[2]])
  assert.equal(grouped.similar[0].source_locator, '2쪽')
})

test('DNA summary avoids duplicates and ignores baseline or empty excerpts', () => {
  const repeated = { kind: 'new', text: '새 내용' }
  assert.deepEqual(groupDnaEvidence([repeated, repeated, { kind: 'baseline', text: '기준' }, { kind: 'new', text: '' }]), { new: [repeated], similar: [] })
  assert.deepEqual(groupDnaEvidence(), { new: [], similar: [] })
})
