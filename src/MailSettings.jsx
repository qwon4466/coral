import { useEffect, useState } from 'react'

const post = body => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export default function MailSettings({ available, request, notify }) {
  const [status, setStatus] = useState(null)
  const [history, setHistory] = useState([])
  const [address, setAddress] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const refresh = async () => { const [config, log] = await Promise.all([request('/mail/status'), request('/mail/history')]); setStatus(config); setHistory(log.history) }
  useEffect(() => { if (available) refresh().catch(exc => notify(exc.message, true)) }, [available])
  const connectNaver = async () => { setBusy(true)
    try { await request('/mail/naver/connect', post({ address, app_password: password })); setPassword(''); await refresh(); notify('네이버 메일 연결 정보를 암호화해 저장했습니다.') }
    catch (exc) { notify(exc.message, true) } finally { setBusy(false) } }
  const connectGmail = async () => { setBusy(true)
    try { const result = await request('/mail/gmail/start'); window.location.assign(result.url) }
    catch (exc) { notify(exc.message, true); setBusy(false) } }
  const disconnect = async provider => { setBusy(true)
    try { await request('/mail/disconnect', post({ provider })); await refresh(); notify('메일 연결을 해제했습니다.') }
    catch (exc) { notify(exc.message, true) } finally { setBusy(false) } }
  const test = async provider => { setBusy(true)
    try { const result = await request('/mail/test', post({ provider })); notify(result.message) }
    catch (exc) { notify(exc.message, true) } finally { setBusy(false) } }
  return <section className="setting-card wide mail-settings"><h2>Coral Mail · 계정 연결</h2>
    {!available ? <p className="notice">현재 공개 주소는 로그인 없이 열리므로 메일 발송이 잠겨 있습니다. 소유자 전용 Cloudflare Access와 서버 메일 암호화 키를 설정한 뒤 사용할 수 있습니다.</p> : <>
      <p>메일 계정의 일반 로그인 비밀번호는 입력하지 않습니다. 네이버는 2단계 인증 후 발급한 애플리케이션 비밀번호를 사용합니다.</p>
      <div className="mail-connections">{status?.connections?.map(item => <div key={item.provider}><strong>{item.provider === 'naver' ? '네이버 메일' : 'Gmail'}</strong><span>{item.address}</span><button className="secondary small" disabled={busy} onClick={() => test(item.provider)}>연결 테스트</button><button className="secondary small" disabled={busy} onClick={() => disconnect(item.provider)}>연결 해제</button></div>)}</div>
      <div className="mail-settings-grid"><div><h3>네이버 메일</h3><label>네이버 이메일<input type="email" value={address} onChange={event => setAddress(event.target.value)} placeholder="name@naver.com" /></label><label>애플리케이션 비밀번호<input type="password" value={password} onChange={event => setPassword(event.target.value)} autoComplete="new-password" /></label><button className="secondary small" disabled={busy || !address || !password} onClick={connectNaver}>네이버 연결</button></div><div><h3>Gmail</h3><p>Google 동의 화면에서 메일 발송 권한을 승인합니다. 받은편지함 읽기 권한은 요청하지 않습니다.</p><button className="secondary small" disabled={busy} onClick={connectGmail}>Google 계정 연결</button></div></div>
      <h3>최근 발송 기록</h3><div className="mail-history">{history.length ? history.map(item => <div key={item.id}><strong>{item.subject}</strong><span>{item.provider} → {item.recipient} · {item.document_ids.length}개 자료</span><small>{item.status === 'accepted' ? '메일 서버 접수 완료 · 수신/열람은 미확인' : item.status === 'needs_review' ? '결과 확인 필요' : item.status === 'failed' ? `발송 실패 · ${item.error}` : '발송 대기 또는 진행 중'} · {item.created_at?.slice(0, 16)}</small></div>) : <p className="muted">발송 기록이 없습니다.</p>}</div><button className="secondary small" onClick={() => refresh().catch(exc => notify(exc.message, true))}>기록 새로고침</button>
    </>}
  </section>
}
