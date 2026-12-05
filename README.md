# Coral

내 컴퓨터에서 실행하는 개인 자료 검색 웹서비스입니다. 파일·사진·스크린샷·텍스트·공개 URL을 저장하면 원본을 보관하고, 내용을 추출해 요약·주제를 생성합니다. 제목과 본문을 검색하고 원문을 확인할 수 있으며, 2D 산호초 지도에서 카테고리·세부 주제·문서의 성장과 관계를 탐색합니다.

## Docker로 실행

Docker Desktop과 Docker Compose를 설치한 뒤 이 폴더에서 실행합니다.

```bash
docker compose up --build -d
```

[http://127.0.0.1:8765](http://127.0.0.1:8765)에 접속하세요. 데이터는 `archive_data`라는 Docker 영구 볼륨에 저장됩니다. 컨테이너를 다시 만들어도 자료는 유지됩니다. 기본 바인딩은 이 컴퓨터의 `127.0.0.1`입니다.

```bash
docker compose logs -f archive
docker compose down
```

`docker compose down -v`는 볼륨까지 삭제하므로 저장 자료를 보존하려면 사용하지 마세요.

## 무료 고정 Cloudflare 주소로 접속

무료 Worker 주소는 `https://coral.hkl9292.workers.dev`입니다. 브라우저 요청은 **Worker → VPC Service → Cloudflare Tunnel → 내 PC의 서버** 순서로 전달됩니다. 원본과 데이터베이스는 PC에 남습니다. PC·서버·Tunnel이 실행 중일 때만 접속됩니다. Workers VPC는 현재 무료 베타이므로 향후 가격이나 설정이 바뀔 수 있습니다. [Workers VPC 시작 안내](https://developers.cloudflare.com/workers-vpc/get-started/)를 참고하세요.

이 주소는 로그인 없이 열립니다. 주소를 아는 사람은 자료 조회·다운로드·추가·수정·삭제와 백업 다운로드를 할 수 있으므로 개인 자료를 올리기 전에 공개 범위를 확인하세요. Worker와 로컬 서버 사이에는 별도의 `ARCHIVE_PROXY_SECRET` 검증을 유지합니다. 비밀값을 저장소에 공개하지 마세요.

1. Docker Desktop을 설치하고 `docker compose --env-file .env.fixed -f compose.fixed.yaml up --build -d`로 앱을 실행합니다. `.env.fixed`가 없다면 `.env.fixed.example`을 복사하고 긴 임의 연결 비밀값 `ARCHIVE_PROXY_SECRET`을 설정합니다. 로컬 포트는 `127.0.0.1:8765`에만 바인딩됩니다.
2. Cloudflare에 `archive-atlas-origin` Tunnel과 `archive-atlas-local` VPC Service를 만듭니다. 서비스 Host는 `localhost`, HTTP 포트는 `8765`입니다. Tunnel에 공개 호스트 이름을 추가하지 않습니다. 공식 `cloudflared`를 PC에서 실행해 연결합니다.
3. `wrangler.fixed.example.jsonc`를 `wrangler.jsonc`로 복사하고 VPC Service ID를 넣습니다. Worker 이름은 `coral`, `workers_dev`는 `true`입니다. `pnpm install`과 `pnpm exec wrangler login`을 실행합니다. `ARCHIVE_PROXY_SECRET`을 Worker secret으로 올린 뒤 `worker/index.js`를 배포합니다. 비밀값을 설정하지 않은 Worker는 요청을 `503`으로 차단합니다.
4. 고정 주소에서 로그인 없이 `/api/health`가 `200`인지 확인합니다. Tunnel이 꺼져 있으면 `502`가 반환됩니다. 원본 업로드는 파일당 90 MiB로 제한됩니다.

이 PC에서는 Docker가 아직 설치되어 있지 않아 현재 Python 서버를 보호 모드로 실행합니다. Windows 로그인 시 `ArchiveAtlas-FixedAddress` 예약 작업이 [`start-fixed-service.ps1`](start-fixed-service.ps1)을 실행하여 서버와 Tunnel을 시작합니다. 발표할 때는 연구실 PC를 켜 두고 Windows에 로그인한 상태를 유지하세요. 화면 잠금은 괜찮지만 종료·절전·네트워크 단절 시 외부 접속이 중단됩니다. Python 실행 파일은 현재 이 PC의 Codex 런타임 경로를 사용하므로 런타임이 제거되면 예약 작업을 수정해야 합니다. 시작 기록은 `.runtime/startup.log`에 남습니다. 컨테이너로 운영하려면 Docker Desktop 설치 후 위 Compose 명령으로 전환하세요. Cloudflare Free의 Worker 요청 한도는 [Workers 제한](https://developers.cloudflare.com/workers/platform/limits/)에서 확인할 수 있습니다.

## 무료 임시 Cloudflare 주소로 미리 보기

도메인을 구매하지 않아도 Cloudflare Quick Tunnel로 `https://...trycloudflare.com` 주소를 받을 수 있습니다. 이 주소는 **임시 주소**이며 Tunnel을 다시 시작하면 바뀝니다. Cloudflare는 Quick Tunnel을 개발·시험용으로 안내합니다. 이 구성은 `--allowed-mail`을 필수로 지정해 해당 이메일로 받은 일회용 PIN을 입력한 사용자만 통과시킵니다.

Docker Desktop을 설치하고 아래 명령을 실행하세요. `.env.quick`의 `QUICK_ALLOWED_EMAIL`에는 본인이 받을 수 있는 이메일 **하나**를 입력합니다.

```powershell
Copy-Item .env.quick.example .env.quick
# .env.quick에서 QUICK_ALLOWED_EMAIL을 채운 뒤
docker compose --env-file .env.quick -f compose.quick.yaml up --build -d
docker compose --env-file .env.quick -f compose.quick.yaml logs cloudflared
```

로그에 표시된 `https://...trycloudflare.com` 링크를 여세요. PC와 Docker가 켜져 있어야 접속할 수 있으며, 서버 포트는 호스트에 공개하지 않습니다. 중지할 때는 다음을 사용합니다.

```powershell
docker compose --env-file .env.quick -f compose.quick.yaml down
```

이 구성은 위 고정 주소 구성과 **동시에 실행하지 않습니다.** Cloudflare의 [Quick Tunnel 가이드](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)에 따라 주소가 매번 바뀌고 가용성 보장이 없으므로 상시 운영 주소로 쓰지 않습니다.

## Cloudflare Access로 외부에서 접속

이 방식은 서비스와 자료를 **내 PC의 Docker 볼륨에 둔 채** Cloudflare Tunnel로 외부 접속을 엽니다. PC와 Docker가 켜져 있어야 접속할 수 있습니다. Cloudflare가 외부 요청을 중계하므로 자료의 네트워크 트래픽은 Cloudflare를 경유합니다. Cloudflare에 연결된 도메인이 필요합니다.

개인 자료와 전체 백업 API가 있으므로 **Access 정책을 먼저 만들고, 그다음 Tunnel 경로를 만드세요.** Access가 없는 공개 Tunnel 경로는 누구나 접속할 수 있습니다.

1. Cloudflare 대시보드 **Zero Trust → Access controls → Applications**에서 **Self-hosted and private** 앱을 만듭니다. 전체 호스트 이름(예: `archive.example.com`)을 지정하고, Allow 정책에는 본인 이메일만 넣습니다. 필요한 로그인 방법(예: One-time PIN)을 설정합니다. 앱의 **Application Audience (AUD) Tag**를 복사합니다.
2. **Networking → Tunnels**에서 원격 관리 Tunnel을 만들고, 공개 호스트 이름을 위 Access 앱과 똑같이 지정합니다. Service URL은 **`http://archive:8765`**입니다. Tunnel 경로에서 **Protect with Access**도 켭니다. Docker 실행용 Tunnel 토큰을 복사합니다.
3. 이 폴더에서 `.env.cloudflare.example`을 `.env.cloudflare`로 복사해 값을 채웁니다. `CF_ACCESS_TEAM`에는 `my-team.cloudflareaccess.com`이 아니라 **`my-team`** 부분만, `CF_ACCESS_AUD`에는 위 AUD Tag, `ARCHIVE_PUBLIC_HOSTNAME`에는 공개 주소의 호스트 부분(예: `archive.example.com`), `TUNNEL_TOKEN`에는 Tunnel 토큰을 넣습니다. `.env.cloudflare`은 Git 및 Docker 빌드에서 제외됩니다. 토큰을 채팅이나 저장소에 올리지 마세요.
4. Cloudflare 전용 구성으로 실행합니다.

```powershell
Copy-Item .env.cloudflare.example .env.cloudflare
# .env.cloudflare 값을 채운 뒤
docker compose --env-file .env.cloudflare -f compose.cloudflare.yaml up --build -d
```

이 구성은 PC의 포트를 외부에 공개하지 않으며, 서버가 Cloudflare Access JWT의 서명·발급자·앱 AUD·만료를 다시 검증합니다. 로컬에서 인증 없이 접속하는 기존 구성은 `docker compose up --build -d`로 별도로 실행할 수 있습니다. 두 구성을 동시에 실행하지 마세요. 같은 Docker 볼륨을 사용하려면 이 폴더에서 명령을 실행하고 Compose 프로젝트 이름을 바꾸지 마세요.

Cloudflare 경유 업로드는 기본 **90 MiB/파일**로 제한합니다. Cloudflare Free·Pro의 요청 본문 한도는 100 MB이므로 여유를 둔 값입니다. 더 큰 파일은 로컬 구성에서 업로드하거나, 사용 중인 Cloudflare 요금제의 한도를 확인한 뒤 `.env.cloudflare`의 `ARCHIVE_MAX_FILE_MB`를 조정하세요.

브라우저 시크릿 창에서 공개 주소를 열어 Access 로그인 화면이 먼저 뜨는지 확인하고, 허용하지 않은 계정의 접속도 차단되는지 확인하세요. 서비스 중지 시에는 다음을 사용합니다.

```powershell
docker compose --env-file .env.cloudflare -f compose.cloudflare.yaml down
```

Tunnel과 Access 설정 절차는 [Cloudflare의 공개 자체 호스팅 앱 가이드](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)와 [Tunnel 가이드](https://developers.cloudflare.com/tunnel/get-started/)를 기준으로 했습니다.

## 기본 사용 흐름

새로운 Coral DNA는 추출 문단과 저장 당시의 기존 자료를 비교하여 근거·위치와 함께 중복, 보완, 상충 가능성 및 비교 범위 내 신규 내용을 보여줍니다. 작업 범주의 프로젝트 산호초에는 Evolution 타임라인과 문서 2개 비교 기능이 있습니다. 두 기능은 각각 `CORAL_DNA_ENABLED=0`, `CORAL_EVOLUTION_ENABLED=0`으로 끌 수 있습니다.

이메일 공유는 소유자 인증이 없는 기본 공개 주소에서 잠겨 있습니다. 안전한 Cloudflare Access 구성, 네이버/Gmail 연동 및 테스트 방법은 [Coral Mail 설정](docs/CORAL_MAIL.md)에 있습니다.

Reef Compare는 상대방이 직접 내보낸 산호초 비교 목록(JSON)을 받아 비교하는 방식으로 시작합니다. 파일·본문·문단 해시로 동일 자료를 확인하고, 키워드 기반 유사 자료는 원문 검토가 필요한 것으로 표시합니다. 비교 목록에 원본 파일은 담지 않습니다. 현재 공개 주소에서는 비활성화되며 인증 설정과 공개 범위는 [산호초 비교 안내](docs/REEF_COMPARE.md)를 참고하세요.

1. 대시보드에 파일을 드롭하거나 **자료 추가**에서 파일·URL·텍스트를 저장합니다.
2. 백그라운드 작업이 원본에서 내용을 추출하고 요약과 태그를 만듭니다. 실패해도 원본은 남습니다.
3. **통합 검색**에서 제목·본문·주제 단어로 찾습니다. **저장 자료로 답변하기**는 근거 자료를 함께 표시합니다.
4. 결과를 열어 원본과 추출 위치를 확인하고, 제목·요약·태그를 수정합니다. 수정 이력에서 이전 값을 복원할 수 있습니다.
5. **산호초 지도**에서 사용 목적별 해양 영역, 과목·프로젝트 산호초, 문서 유형 군체와 문서 가지를 탐색합니다. 문서를 선택하면 우측 분석 패널에서 요약·실제 단어 빈도 TOP 10·연관 문서를 봅니다. 산호초를 선택해 문서들을 순서대로 병합하고 Markdown으로 내려받거나 새 자료로 저장할 수 있습니다.

### 본문 기반 계층 분류

새 자료는 원본 저장 → 본문 추출 → 작성 목적 판단 → `학업/작업/개인/기타` 대분류 → 과목·프로젝트·활동 산호초 → 문서 유형 군체 순서로 처리합니다. 파일명은 자동 분류의 근거로 사용하지 않습니다. 본문이 없거나 목적이 모호하면 `기타/검토 필요`로 남기고 이유와 원문 위치를 보여줍니다. 연도·주차·태그는 산호초 이름으로 만들지 않습니다. 기존 과목·프로젝트명과 별칭은 정규화해 재사용하며 사용자가 확정한 경로는 재분석으로 덮어쓰지 않습니다.

**설정 → 기존 자료 재분류**에서 개별·선택·전체 문서의 새 경로를 비동기로 미리 보고 원하는 결과만 적용합니다. 미리보기는 원본과 기존 분류를 바꾸지 않습니다. 적용 시 원본 파일, 문서 ID, 단어 빈도 결과를 보존하고 변경 이력을 남깁니다. 분류 결과의 참고 점수는 통계적 정확도를 보증하지 않습니다. AI 제공자가 연결되면 구조화된 모델 제안을 원문 근거와 대조한 뒤 사용하고, 연결되지 않은 기본 환경에서는 본문 구조와 목적 표현을 이용한 로컬 분류를 사용합니다.

## AI 설정

AI 제공자가 없는 기본 설정(`AI_PROVIDER=none`)에서도 파일 추출, 키워드 검색, 규칙 기반 요약·분류와 근거 제시는 작동합니다. 더 자연스러운 요약·질의응답은 로컬 Ollama 또는 별도 OpenAI API를 선택할 수 있습니다.

```bash
cp .env.example .env
```

Windows PowerShell에서는 `Copy-Item .env.example .env`를 사용하세요.

- 로컬 Ollama: PC에서 Ollama를 실행하고 모델을 받은 뒤 `.env`에 `AI_PROVIDER=ollama`, `AI_MODEL=사용할_모델`을 설정합니다. Docker Desktop은 기본 `host.docker.internal:11434`로 접속합니다.
- OpenAI API: `.env`에 `AI_PROVIDER=openai`, `OPENAI_API_KEY=...`를 설정합니다. 자료 내용이 외부 API로 전송됩니다.
- 설정을 바꾼 뒤 `docker compose up -d --force-recreate`로 다시 시작합니다.

ChatGPT 웹 구독은 이 서버의 자동 API 호출 권한과 별도입니다. 외부 API 사용에는 별도 API 설정과 요금이 필요할 수 있습니다.

## 지원 형식과 현재 범위

| 형식 | 처리 |
| --- | --- |
| TXT, MD, HTML, JSON, CSV, TSV | 텍스트와 줄·행 위치 추출 |
| PDF | 내장 텍스트 추출, 스캔 PDF는 첫 50쪽을 5쪽씩 OCR 시도 |
| DOCX, XLSX, PPTX | 문단·표·시트·슬라이드 텍스트 추출 |
| XLS | 시트·행 텍스트 직접 추출 |
| DOC | `antiword` 또는 설치된 LibreOffice 변환으로 추출 |
| PPT | 설치된 LibreOffice가 있으면 PPTX로 변환해 추출, 없으면 원본 보관·실패 이유 표시 |
| PNG, JPG, WEBP 등 이미지 | 한국어·영어 OCR |
| HWPX | XML 문단 텍스트 추출 |
| HWP | HWP 5.x 텍스트·표 추출. 암호 문서와 오래된 HWP 3.x는 원본만 보관 |
| 그 밖의 파일 | 원본 보관, 내용 추출 미지원 상태 표시 |
| 공개 URL | 접근 가능한 HTML·텍스트·PDF 스냅샷 추출. 로그인·차단된 페이지는 링크만 보관 |

카카오톡, Google Docs·Sheets, 유튜브 등은 내보낸 파일이나 공개 링크를 먼저 저장할 수 있습니다. 자동 계정 연동과 영상 자막 수집은 아직 구현하지 않았습니다. 검색은 SQLite FTS5와 단어·부분 문자열 일치를 사용합니다. 연관 문서는 실제 본문·태그·주요 단어의 유사도로 계산하며, AI 제공자와 임베딩 모델이 설정되면 저장된 의미 벡터도 사용합니다. 관계가 충분하지 않으면 물고기나 연관 목록을 만들지 않습니다. Word 빈도는 kiwipiepy 형태소 분석으로 계산하고, 설치되지 않은 환경에서는 기본 단어 분리로 표시합니다. AI 통합·요약 병합은 AI 제공자가 설정된 경우에만 실행하며, 설정되지 않았으면 실패 이유를 보여줍니다. 단순 병합은 AI 없이 동작합니다.

## 백업과 복원

설정 화면의 **전체 백업 다운로드**는 SQLite 데이터베이스와 원본 파일을 ZIP으로 받습니다. 복원은 서비스를 중지하고 실행하세요.

```bash
docker compose down
docker compose run --rm -v "/백업파일이_있는_폴더:/backup:ro" archive python -m backend.restore /backup/coral-backup.zip --data-dir /data --confirm-stopped
docker compose up -d
```

복원 전 데이터는 같은 볼륨의 `/data/before-restore`에 보관됩니다. 해당 폴더가 이미 있으면 안전을 위해 복원을 중단합니다. Windows에서 경로 볼륨 마운트 구문은 사용 중인 셸에 맞게 입력하세요.

## 개발 실행과 검증

Docker 없이도 Python 3.12+, Node 22+에서 개발할 수 있습니다.

```bash
pnpm install
pnpm build
python -m backend.server
```

개발 중 화면 자동 갱신은 다른 터미널에서 `pnpm dev`를 실행하고 [http://127.0.0.1:5173](http://127.0.0.1:5173)에 접속합니다. Python에서 `pip install -r requirements.txt`를 실행하면 문서 추출 기능을 사용할 수 있습니다. OCR에는 Tesseract와 Poppler 실행 파일이 추가로 필요하며 Docker 이미지에는 포함됩니다.

고정 주소용 Windows 시작 스크립트는 `.runtime/python-packages`가 있으면 그 안의 패키지를 읽습니다. 관리형 Python에 직접 설치할 수 없을 때 `python -m pip install --target .runtime/python-packages -r requirements.txt`로 설치한 뒤 `start-fixed-service.ps1`을 다시 실행하세요. 기존 HWP 원본을 포함한 문서는 **다시 분석**을 누르면 새 추출 결과가 저장됩니다.

```bash
python -m unittest discover -s backend/tests -v
```

핵심 모듈은 `backend/store.py`(영구 저장·검색·재분류·병합 작업), `backend/extract.py`(형식별 추출), `backend/classification.py`(본문 근거 기반 계층 분류), `backend/insights.py`(단어 빈도·연관성), `backend/ai.py`(선택적 AI 요약·분류 제안·임베딩·병합), `backend/server.py`(로컬 API), `src/Map.jsx`(2D 산호초와 물고기), `src/AnalysisPanel.jsx`(문서 분석), `src/ReclassifyPanel.jsx`(재분류 미리보기), `src/MergePanel.jsx`(문서 병합)입니다. 기존 SQLite 데이터는 시작 시 추가 테이블과 컬럼만 생성해 보존합니다. 제품 정의는 [PRD·SRS 문서](docs/개인_자료_검색_서비스_PRD_SRS.docx)에 있습니다.
