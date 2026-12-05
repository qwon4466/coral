# Coral Mail 설정

Coral Mail은 기본적으로 꺼져 있습니다. 현재의 로그인 없는 고정 Worker 주소에서는 메일 계정 연결과 발송 API가 `403`으로 차단됩니다. 운영 자료를 외부로 보내기 전에 **소유자 이메일만 허용하는 Cloudflare Access**를 앱 전체에 적용하고, `compose.cloudflare.yaml` 구성으로 실행해야 합니다. 메일 연결 정보는 로컬 SQLite에 암호화해 저장하며 키는 서버 환경변수에만 둡니다. 키를 잃으면 저장된 계정을 다시 연결해야 합니다.

1. `ARCHIVE_REQUIRE_CF_ACCESS=1` 구성과 `CF_ACCESS_TEAM`, `CF_ACCESS_AUD`, `ARCHIVE_PUBLIC_HOSTNAME`을 설정합니다. Access 정책에 소유자 주소만 허용합니다.
2. `.env.cloudflare`에 `CORAL_MAIL_OWNER_EMAIL`을 그 Access 이메일과 동일하게 설정합니다.
3. 서버의 Python 환경에서 `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`를 실행해 생성한 키를 `CORAL_MAIL_KEY`에 설정합니다. 키를 저장소에 커밋하지 않습니다.
4. `CORAL_MAIL_ENABLED=1`로 바꾸고 서비스를 재시작합니다. 설정 → Coral Mail에서 계정을 연결합니다.

## 네이버 메일

네이버 계정의 2단계 인증과 외부 메일 프로그램 사용 설정을 켜고 **애플리케이션 비밀번호**를 발급합니다. CORAL에는 일반 로그인 비밀번호를 넣지 않습니다. 발송은 `smtp.naver.com:465`의 SSL 연결을 사용합니다. 계정 연결 후 **연결 테스트**는 SMTP 로그인만 확인하며 실제 메일은 보내지 않습니다. [네이버 공식 SMTP 설정](https://help.naver.com/service/21991/contents/21341?lang=ko&osType=PC), [애플리케이션 비밀번호 안내](https://help.naver.com/service/5640/contents/8584?lang=ko&osType=COMMONOS)를 참고하세요.

## Gmail

Google Cloud에서 Gmail API를 활성화하고 OAuth 동의 화면을 설정합니다. 웹 애플리케이션 OAuth 클라이언트를 만든 다음 `.env.cloudflare`에 `CORAL_GMAIL_CLIENT_ID`, `CORAL_GMAIL_CLIENT_SECRET`, `CORAL_GMAIL_REDIRECT_URI=https://내-Access-호스트/api/mail/gmail/callback`을 설정합니다. Google Cloud의 승인된 리디렉션 URI에도 **완전히 같은 주소**를 등록합니다. 테스트 상태라면 소유자 계정을 테스트 사용자로 등록합니다.

연결 버튼은 `gmail.send`, `openid`, `email` 범위만 요청합니다. 서버는 일회용 `state`, PKCE, 등록된 리디렉션 URI와 Google의 토큰 검증 결과를 확인한 뒤 새로 고침 토큰을 암호화해 저장합니다. [Gmail OAuth 서버 흐름](https://developers.google.com/workspace/gmail/api/auth/web-server), [Gmail API 발송](https://developers.google.com/workspace/gmail/api/guides/sending)을 참고하세요.

## 발송 범위와 확인

문서 또는 산호초의 **이메일 공유**에서 원본 자료를 선택하고 수신자·제목·본문을 미리 본 뒤 **최종 발송**을 눌러야 작업이 등록됩니다. 여러 원본은 파일명을 구분해 ZIP으로 첨부합니다. 요약과 단어 빈도는 선택한 경우에만 포함합니다. ZIP 12MB 초과는 명시적으로 실패하며 다운로드 링크 전환은 아직 지원하지 않습니다. 발송 기록의 `accepted`는 제공자의 **접수**를 뜻하고 상대방의 수신·열람을 뜻하지 않습니다. 이미 보낸 첨부파일은 회수할 수 없습니다.

실제 계정 연결과 메일 발송은 테스트 계정이 준비된 뒤 별도로 검증해야 합니다. 자동 테스트는 외부 발송을 Mock으로 대체합니다. Cloudflare Worker는 메일을 직접 보내지 않고 기존 VPC/Tunnel을 통해 PC의 Python 서버로 요청을 전달합니다. 네이버 SMTP 연결은 그 Python 서버에서 발생합니다.
