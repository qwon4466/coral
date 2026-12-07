import { useEffect, useState } from 'react'

export default function ShareModal({ documents, title, available, request, onClose, notify }) {
  const [connections, setConnections] = useState([])
  const [maxAttachmentMb, setMaxAttachmentMb] = useState(null)
  const [provider, setProvider] = useState('')
  const [recipient, setRecipient] = useState('')
  const [cc, setCc] = useState('')
  const [subject, setSubject] = useState(`${title || 'CORAL 자료'} 공유`)
  const [body, setBody] = useState('CORAL에서 선택한 자료를 공유합니다.')
  const [selected, setSelected] = useState(documents.map(item => item.id))
  const [includeAnalysis, setIncludeAnalysis] = useState(false)
  const [preview, setPreview] = useState(false)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  useEffect(() => { if (available) request('/mail/status').then(value => { setConnections(value.connections); setMaxAttachmentMb(value.max_attachment_mb); setProvider(value.connections[0]?.provider || '') }).catch(exc => notify(exc.message, true)) }, [available, request, notify])
  const toggle = id => setSelected(previous => previous.includes(id) ? previous.filter(value => value !== id) : [...previous, id])
  const sender = connections.find(item => item.provider === provider)?.address || ''
  const download = async () => {
    setBusy(true)
    try {
      const response = await fetch('/api/documents/download-zip', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ document_ids: selected }) })
      if (!response.ok) { const error = await response.json(); throw new Error(error.error || '압축 다운로드에 실패했습니다.') }
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a'); link.href = url; link.download = 'coral-selected.zip'; link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (exc) { notify(exc.message, true) } finally { setBusy(false) }
  }
  const send = async () => { setBusy(true)
    try { const response = await request('/mail/send', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ provider, recipient, cc, subject, body, document_ids: selected, include_analysis: includeAnalysis, request_id: crypto.randomUUID() }) })
      setResult(response); notify('발송 작업을 등록했습니다. 결과는 설정의 발송 기록에서 확인하세요.')
    } catch (exc) { notify(exc.message, true) } finally { setBusy(false) } }
  return <div className="modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose() }}><div className="upload-modal share-modal" role="dialog" aria-modal="true" aria-label="이메일로 자료 공유"><div className="modal-heading"><div><span className="eyebrow">CORAL MAIL</span><h2>이메일로 자료 공유</h2></div><button className="icon-button" onClick={onClose} aria-label="닫기">×</button></div>
    <div className="share-documents"><strong>자료 선택 · {selected.length}개</strong><button onClick={() => setSelected(documents.map(item => item.id))}>전체 선택</button>{documents.map(item => <label key={item.id}><input type="checkbox" checked={selected.includes(item.id)} onChange={() => toggle(item.id)} />{item.title || item.label || item.original_name}</label>)}<button className="secondary" disabled={busy || !selected.length} onClick={download}>{busy ? '처리 중…' : '선택 자료 ZIP 다운로드'}</button></div>
    {!available ? <p className="notice">소유자 인증이 설정되지 않아 이메일 발송이 잠겨 있습니다. 설정 화면의 Coral Mail 안내를 확인하세요.</p> : !connections.length ? <p className="notice">설정에서 네이버 메일 또는 Gmail을 먼저 연결해 주세요.</p> : result ? <div className="notice">발송 작업 #{result.id} 등록 완료. 메일 서버 접수 여부는 공유 관리의 발송 기록에서 확인해 주세요.</div> : preview ? <div className="share-preview"><p><strong>보내는 주소:</strong> {sender}</p><p><strong>받는 주소:</strong> {recipient}{cc ? ` · 참조 ${cc}` : ''}</p><p><strong>제목:</strong> {subject}</p><p>{body}</p><p><strong>ZIP 첨부:</strong> 선택한 원본 {selected.length}개{includeAnalysis ? ' · 요약·단어 빈도 포함' : ''}</p><p className="analysis-explain">첨부 ZIP은 최대 {maxAttachmentMb}MB입니다. 메일 서비스의 크기 제한으로 실제 전송 가능 용량은 더 작을 수 있습니다.</p><button className="secondary" onClick={() => setPreview(false)}>수정</button><button className="primary" disabled={busy} onClick={send}>{busy ? '등록 중…' : '최종 발송'}</button></div> : <div className="share-fields"><label>발신 서비스<select value={provider} onChange={event => setProvider(event.target.value)}>{connections.map(item => <option key={item.provider} value={item.provider}>{item.provider === 'naver' ? '네이버' : 'Gmail'} · {item.address}</option>)}</select></label><label>수신 이메일<input type="email" value={recipient} onChange={event => setRecipient(event.target.value)} /></label><label>참조 이메일 (선택)<input type="email" value={cc} onChange={event => setCc(event.target.value)} /></label><label>제목<input value={subject} onChange={event => setSubject(event.target.value)} maxLength={200} /></label><label>본문<textarea value={body} onChange={event => setBody(event.target.value)} rows={4} /></label><label><input type="checkbox" checked={includeAnalysis} onChange={event => setIncludeAnalysis(event.target.checked)} /> AI 요약과 실제 단어 빈도를 ZIP에 포함</label><button className="primary" disabled={!recipient || !subject || !selected.length} onClick={() => setPreview(true)}>발송 내용 미리보기</button></div>}
  </div></div>
}
