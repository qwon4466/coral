from datetime import date
from pathlib import Path
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT

OUT = Path(__file__).with_name('개인_자료_검색_서비스_PRD_SRS.docx')
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.top_margin, sec.bottom_margin = Cm(2.15), Cm(2.1)
sec.left_margin, sec.right_margin = Cm(2.15), Cm(2.15)
sec.header_distance, sec.footer_distance = Cm(1.1), Cm(1.1)

BLACK = RGBColor(0, 0, 0)
MUTED = RGBColor(70, 80, 90)
WHITE = RGBColor(255, 255, 255)
HEADER_FILL = '253B53'
ALT_FILL = 'F4F7FA'
BORDER = 'D9D9D9'

def set_font(style, size, bold=False):
    style.font.name = 'Malgun Gothic'
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = BLACK
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement('w:rFonts'); rpr.insert(0, rfonts)
    for attr in ('ascii', 'hAnsi', 'eastAsia', 'cs'):
        rfonts.set(qn('w:' + attr), 'Malgun Gothic')

styles = doc.styles
set_font(styles['Normal'], 9.3)
styles['Normal'].paragraph_format.space_after = Pt(5)
styles['Normal'].paragraph_format.line_spacing = 1.24
set_font(styles['Title'], 21, True)
styles['Title'].paragraph_format.space_after = Pt(15)
title_ppr = styles['Title'].element.get_or_add_pPr()
title_border = title_ppr.find(qn('w:pBdr'))
if title_border is not None:
    title_ppr.remove(title_border)
set_font(styles['Heading 1'], 14, True)
styles['Heading 1'].paragraph_format.space_before = Pt(16)
styles['Heading 1'].paragraph_format.space_after = Pt(7)
styles['Heading 1'].paragraph_format.keep_with_next = True
set_font(styles['Heading 2'], 10.7, True)
styles['Heading 2'].paragraph_format.space_before = Pt(11)
styles['Heading 2'].paragraph_format.space_after = Pt(5)
styles['Heading 2'].paragraph_format.keep_with_next = True
for name in ('List Bullet', 'List Number'):
    set_font(styles[name], 9.3)
    styles[name].paragraph_format.space_after = Pt(3)
    styles[name].paragraph_format.line_spacing = 1.18

small = styles.add_style('Small Note', WD_STYLE_TYPE.PARAGRAPH)
set_font(small, 8.3)
small.paragraph_format.space_after = Pt(4)
small.paragraph_format.line_spacing = 1.15

def shade(cell, fill):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = tcpr.find(qn('w:shd'))
    if shd is None:
        shd = OxmlElement('w:shd'); tcpr.append(shd)
    shd.set(qn('w:fill'), fill)

def cell_border(cell):
    tcpr = cell._tc.get_or_add_tcPr()
    borders = tcpr.find(qn('w:tcBorders'))
    if borders is None:
        borders = OxmlElement('w:tcBorders'); tcpr.append(borders)
    for edge in ('top','left','bottom','right'):
        el = borders.find(qn('w:'+edge))
        if el is None:
            el = OxmlElement('w:'+edge); borders.append(el)
        el.set(qn('w:val'), 'single'); el.set(qn('w:sz'), '4'); el.set(qn('w:color'), BORDER)

def cell_margin(cell, value=90):
    tcpr = cell._tc.get_or_add_tcPr()
    mar = tcpr.find(qn('w:tcMar'))
    if mar is None:
        mar = OxmlElement('w:tcMar'); tcpr.append(mar)
    for side in ('top','left','bottom','right'):
        x = mar.find(qn('w:'+side))
        if x is None:
            x = OxmlElement('w:'+side); mar.append(x)
        x.set(qn('w:w'), str(value)); x.set(qn('w:type'), 'dxa')

def table(headers, rows, widths, font_size=8.0):
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for i, h in enumerate(headers):
        c = t.rows[0].cells[i]; c.width = Cm(widths[i]); c.text = h
        shade(c, HEADER_FILL); cell_border(c); cell_margin(c, 110)
        c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for p in c.paragraphs:
            p.paragraph_format.space_after = Pt(0)
            for run in p.runs:
                run.bold = True; run.font.color.rgb = WHITE; run.font.size = Pt(font_size)
    t.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
    for j, row in enumerate(rows):
        cells = t.add_row().cells
        for i, val in enumerate(row):
            c = cells[i]; c.width = Cm(widths[i]); c.text = str(val)
            if j % 2: shade(c, ALT_FILL)
            cell_border(c); cell_margin(c)
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for p in c.paragraphs:
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.12
                if i == 0 and len(headers) > 1 and widths[i] < 2.2:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                for run in p.runs: run.font.size = Pt(font_size)
        trpr = t.rows[-1]._tr.get_or_add_trPr()
        cant = OxmlElement('w:cantSplit'); trpr.append(cant)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)
    return t

def h1(text): return doc.add_paragraph(text, style='Heading 1')
def h2(text): return doc.add_paragraph(text, style='Heading 2')
def para(text, style=None): return doc.add_paragraph(text, style=style)
def bullets(items):
    for item in items: doc.add_paragraph(item, style='List Bullet')
def page(): doc.add_page_break()

def hyperlink(p, label, url):
    part = p.part
    rid = part.relate_to(url, RT.HYPERLINK, is_external=True)
    link = OxmlElement('w:hyperlink'); link.set(qn('r:id'), rid)
    run = OxmlElement('w:r')
    rpr = OxmlElement('w:rPr'); color = OxmlElement('w:color'); color.set(qn('w:val'), '23527C'); rpr.append(color)
    run.append(rpr); txt = OxmlElement('w:t'); txt.text = label; run.append(txt); link.append(run); p._p.append(link)

title = doc.add_paragraph(style='Title')
title.add_run('개인 자료 검색 서비스 제품 및 소프트웨어 요구사항 명세서')
p = doc.add_paragraph()
p.add_run('PRD와 SRS 통합 문서').bold = True
p.paragraph_format.space_after = Pt(15)
table(['항목','기준'], [
    ['문서 버전','1.0'], ['작성일','2026년 11월 26일'], ['제품 단계','개인용 로컬 웹서비스 기획'],
    ['주요 독자','제품 기획자, 개발자, 테스트 담당자'], ['배포 방식','Docker Compose 기반 로컬 실행'],
], [3.2, 13.4], 8.5)

h1('문서 요약')
para('이 서비스는 사용자가 문서, 사진, 스크린샷, 텍스트와 링크를 저장하면 내용을 자동 추출·분류하고, 나중에 기억나는 단서만으로 원문을 찾게 하는 개인용 검색엔진이다. 검색 결과는 원본과 해당 위치를 우선 보여주며, 요약과 질의응답은 확인 가능한 근거를 함께 제시한다.')
para('첫 배포는 한 사용자의 컴퓨터에서 Docker로 실행한다. 원본 파일은 변경하지 않고 영구 데이터 볼륨에 보관한다. 자동 분류는 다중 주제로 관리하며 사용자가 분류 작업을 하지 않아도 검색할 수 있어야 한다. 2D·3D 자료 지도는 전체 자료를 주제와 관계로 탐색하는 별도 화면이다.')
para('이 문서는 제품의 목적과 범위를 PRD로, 구현·검증 가능한 행동을 SRS로 규정한다. P0는 첫 출시의 필수 조건, P1은 다음 확장, P2는 대중화 단계의 후보를 뜻한다.')

h1('핵심 결정')
table(['주제','결정','이유'], [
    ['저장','모든 파일의 원본을 우선 수용한다. 해석 불가 형식은 상태와 이유를 표시한다.','자료 유실을 막되 검색 가능 범위를 정직하게 표시한다.'],
    ['검색','정확한 단어 검색과 의미 검색을 결합한다.','파일명·고유명사와 모호한 기억을 모두 처리한다.'],
    ['AI 편집','요약·메타데이터·파생 노트는 버전으로 편집한다. 원본은 보존한다.','자동 처리 오류를 되돌릴 수 있다.'],
    ['시각화','같은 관계 그래프를 2D 전체 지도와 Three.js 3D 탐색으로 제공한다.','찾기와 발견을 모두 지원한다.'],
    ['AI 제공','로컬 모델 또는 별도 API를 선택한다. ChatGPT 구독 자체에 자동 호출을 의존하지 않는다.','운영 제약과 비용을 분리한다.'],
], [2.1, 7.6, 6.9], 8.0)

h1('1 제품 요구사항')
h2('1.1 문제와 목표')
para('학교, 회사, 일상에서 받은 자료는 카카오톡, 다운로드 폴더, 메모장, 클라우드 문서와 스크린샷에 흩어진다. 사용자는 저장 위치나 정확한 제목을 잊으면 다시 찾기 어렵다. 기존 폴더형 도구는 이름 붙이기, 태그 달기, 카테고리 유지가 꾸준히 필요하다.')
para('제품 목표는 저장 마찰을 줄이고, 다양한 형식을 하나의 검색 대상으로 바꾸며, 검색 결과를 원문까지 추적할 수 있게 만드는 것이다. 사용자가 “지난 학기 장학금 공지”, “전에 본 브랜드 캠페인 사례”라고 입력했을 때 관련 자료를 빠르게 찾아야 한다.')
h2('1.2 대상 사용자와 주요 작업')
table(['사용자','상황','완료해야 할 작업'], [
    ['1차 사용자','한 사람이 자기 PC에서 학업·업무·생활 자료를 모은다.','드롭만으로 저장하고, 모호한 기억으로 검색하여 원문을 연다.'],
    ['향후 일반 사용자','여러 사람이 각자의 자료를 별도 계정에 저장한다.','서로의 자료가 섞이지 않는 개인 검색 공간을 사용한다.'],
], [2.2, 6.4, 8.0], 8.1)
h2('1.3 핵심 사용 시나리오')
bullets([
    '자료 저장: 사용자가 PDF와 스크린샷을 동시에 드롭한다. 처리 상태를 확인하고, 요약과 자동 주제를 검토한다.',
    '자료 회수: “지난번 저장한 브랜드 사례”를 검색한다. 결과의 일치 문단을 보고 원본을 연다.',
    '근거 기반 답변: “이 자료들에서 공통으로 말하는 점은?”이라고 묻는다. 답변의 각 근거를 자료 위치로 이동해 확인한다.',
    '공간 탐색: 2D 지도의 주제 묶음에서 3D로 들어가 연결 자료를 살핀다. 검색 결과로 카메라를 이동하고 상세 패널에서 원본을 연다.',
    '오류 정정: AI가 잘못 붙인 주제를 고친다. 정정은 유지되고 재색인되며 원본은 그대로 남는다.',
])
h2('1.4 제품 원칙')
bullets([
    '원본이 최종 근거다. 요약과 답변만으로 원문을 대체하지 않는다.',
    '저장 시 카테고리 선택을 강요하지 않는다. 한 자료는 여러 주제에 속할 수 있다.',
    '지원하지 않는 형식을 숨기거나 성공으로 표시하지 않는다. 재처리 경로를 제공한다.',
    '3D 시각화는 탐색을 돕는다. 검색 결과 목록과 원문 열기는 항상 별도로 제공한다.',
    '외부 AI 사용 시 전송 범위와 비용을 사용자가 설정한다.',
])

h2('1.5 출시 범위')
table(['단계','포함 기능','완료 기준'], [
    ['P0','일괄 드롭·붙여넣기·URL 저장, 원본 보존, 문서 추출·OCR, 자동 요약·다중 분류, 하이브리드 검색, 원문 미리보기·위치, 편집 이력, Docker 배포, 2D 지도, 기본 3D 탐색, 백업·복원','실제 개인 자료 모음에서 저장부터 원문 회수까지 한 흐름으로 완료'],
    ['P1','브라우저 확장, 감시 폴더, Google Docs·Sheets 연결, 유튜브 자막 수집, 지도 고급 필터·여행 모드, 대량 가져오기','사용자 조작 없이 신규 자료 유입과 관계 탐색 확대'],
    ['P2','다중 사용자·권한, 모바일 공유, 실시간 동기화, 협업, 문서 형식별 직접 편집·내보내기','대중용 서비스로 전환할 때 별도 검토'],
], [1.2, 9.8, 5.6], 7.9)
para('P0의 파일 추출 대상은 TXT·MD·HTML·PDF·DOCX·XLSX·PPTX·CSV·PNG·JPG·WEBP·HWP·HWPX다. HWP·HWPX는 별도 추출 어댑터와 검증용 샘플로 품질을 확인한다. 다른 파일도 원본 저장은 허용하지만 내용 검색 가능 여부를 명확히 표시한다.', 'Small Note')

h2('1.6 주요 화면')
table(['화면','핵심 구성과 행동'], [
    ['저장함','드롭 영역, 붙여넣기, URL 입력, 일괄 처리 진행률, 실패·재시도 목록'],
    ['검색','통합 검색창, 필터, 결과 카드, 일치 문장과 위치, 원문 열기, 관련 자료'],
    ['자료 상세','원본 미리보기, 추출 내용, AI 요약, 주제·개체, 편집 이력, 재분석'],
    ['자료 지도','2D 전체 지도와 3D 탐색 전환, 주제 묶음, 관계 설명, 검색 강조, 미니맵·복귀, 오른쪽 상세 패널'],
    ['설정','AI 제공자, 외부 전송 동의, 저장 경로, 형식별 처리, 백업·복원, 작업 로그'],
], [2.3, 14.3], 8.1)
h2('1.7 성공 지표')
table(['지표','첫 출시 목표','측정 방식'], [
    ['상위 5개 회수율','사용자 실제 질의 50개 중 85% 이상','정답 자료가 검색 상위 5개에 포함된 비율'],
    ['원문 추적성','답변에 사용한 근거 100% 위치 링크 제공','답변 표본에서 링크와 원문 일치 확인'],
    ['저장 안정성','검증 자료 200개 원본 유실 0건','해시 및 재시작·복원 비교'],
    ['분류 유용성','검증 자료의 자동 주제 중 80% 이상 수용 가능','사용자 직접 평가'],
    ['재방문 가치','저장 후 7일 이상 지난 자료 20개 중 17개 이상 회수','실제 사용 과제 수행'],
], [3.0, 5.1, 8.5], 8.0)

h1('2 소프트웨어 요구사항')
h2('2.1 시스템 경계와 배포')
para('P0는 단일 사용자용 Docker Compose 스택이다. 웹 화면은 기본적으로 127.0.0.1에만 노출한다. API 서버가 파일 수집과 검색을 담당하고, 별도 작업자가 추출·OCR·AI 분석을 비동기로 실행한다. PostgreSQL과 pgvector를 메타데이터·텍스트·임베딩 저장소로 사용하며 원본은 별도 영구 볼륨에 저장한다. 키워드 검색에는 PostgreSQL 전체 텍스트 검색과 문자 유사도 검색을 조합한다. 한국어 검색 품질은 실제 질의 세트로 검증한다. [R8–R10]')
table(['입력','처리','결과'], [
    ['파일·링크·텍스트','원본 저장 → 형식 판정 → 텍스트·표·OCR 추출 → 내용 단위와 위치 생성 → AI 요약·분류 → 검색·관계 색인','검색 결과·원문 미리보기·근거 답변·2D 및 3D 자료 지도'],
], [3.3, 9.5, 3.8], 8.0)
para('AI 제공자는 교체 가능한 인터페이스로 둔다. 로컬 모델을 선택하면 자료 분석과 검색이 PC 안에서 처리된다. 외부 API는 사용자가 명시적으로 설정했을 때만 사용한다. AI가 없거나 호출에 실패해도 저장, 추출, 기본 키워드 검색은 동작해야 한다.')
h2('2.2 논리 데이터 모델')
table(['객체','주요 필드','관계 및 목적'], [
    ['Asset','id, sha256, MIME, 원래 이름, 원본 경로, 출처 URL, 저장 시각, 처리 상태','변경되지 않는 원본과 중복 판정'],
    ['Document','id, asset_id, 제목, 유형, 언어, 현재 버전, 요약','사용자가 보는 자료 단위'],
    ['ContentUnit','id, document_id, 텍스트, 페이지·시트·셀·문단 위치, OCR 신뢰도','검색·인용의 최소 단위'],
    ['Topic 및 Entity','표준 이름, 별칭, 유형, 생성 근거','다중 분류와 사람·회사·개념 검색'],
    ['Relation','출발·도착 노드, 관계 유형, 점수, 근거 단위, 생성 방식','2D·3D 지도에서 검증 가능한 연결'],
    ['Embedding','content_unit_id, 모델·버전, 벡터','의미 검색 및 재색인 관리'],
    ['Revision 및 Job','이전 내용, 변경자·시각, 작업 종류·상태·오류','되돌리기, 실패 재시도, 운영 진단'],
], [3.0, 6.3, 7.3], 7.8)
para('지도 좌표와 배치 버전은 별도 저장한다. 관계 자체와 화면상 거리를 혼동하지 않도록 지도는 배치 알고리즘의 시각적 결과로 표시한다. AI가 만든 관계는 근거와 신뢰도를 함께 보관하며, 사용자가 거부한 관계는 재분석으로 자동 복원되지 않아야 한다.')

h2('2.3 기능 요구사항')
para('아래 항목의 “한다”는 P0 출시 요구사항이다. 요구사항 ID는 개발 작업과 테스트 케이스에서 그대로 사용한다.')
h2('자료 수집과 원본 관리')
table(['ID','요구사항','검증 조건'], [
    ['FR-01','사용자는 한 번에 여러 파일을 드롭하거나 선택하고, 텍스트·이미지·URL을 붙여넣어 저장할 수 있다.','혼합 형식 20개를 한 번에 제출하고 각 항목의 결과를 확인한다.'],
    ['FR-02','서버는 허용된 모든 파일의 원본 바이트와 파일명·출처·시간·해시를 보관한다. 내용 추출 불가 형식도 원본은 저장한다.','미지원 파일 업로드 후 원본을 동일 해시로 다시 내려받는다.'],
    ['FR-03','동일 바이트의 중복 파일을 식별한다. 사용자에게 기존 자료 연결 또는 별도 저장 선택을 제공한다.','같은 파일을 두 번 넣어 중복을 표시하고 기존 자료를 훼손하지 않는다.'],
    ['FR-04','각 자료는 대기·처리 중·완료·일부 완료·실패 상태와 단계별 오류·재시도 버튼을 가진다.','추출기를 의도적으로 실패시킨 후 원본 유지와 재처리를 확인한다.'],
    ['FR-05','URL은 주소와 수집 시각을 저장하고 접근 가능한 본문·제목·출처를 스냅샷으로 추출한다. 차단·로그인 페이지는 실패 이유와 링크를 남긴다.','일반 기사와 접근 제한 URL에서 각각 본문 또는 제한 상태를 확인한다.'],
    ['FR-06','업로드는 설정 가능한 크기 상한을 적용한다. 기본 상한은 파일당 200MB이며 초과 시 저장 전 설명을 제공한다.','경계값 이하·초과 파일을 제출해 결과를 확인한다.'],
], [1.3, 8.1, 7.2], 7.8)

h2('내용 추출과 자동 정리')
table(['ID','요구사항','검증 조건'], [
    ['FR-07','P0 지원 형식의 본문과 메타데이터를 추출한다. 스캔 PDF와 이미지에는 OCR을 적용한다. 표는 행·열 구조를 유지한다.','각 형식 검증 자료에서 목표 텍스트와 표 값이 검색된다.'],
    ['FR-08','추출된 내용은 페이지·문단·시트·셀 등 원문 위치가 있는 ContentUnit으로 분할한다.','검색 결과에서 일치한 위치로 이동한다.'],
    ['FR-09','AI는 짧은 요약, 자료 유형, 다중 주제, 사람·회사·브랜드·날짜와 관련 자료 후보를 생성한다.','자료 표본에 생성 결과와 근거·신뢰도를 표시한다.'],
    ['FR-10','분류명은 표준 이름과 별칭으로 관리하고 유사한 새 분류의 무분별한 생성을 억제한다.','동일 개념의 다른 표기를 하나의 보기로 조회한다.'],
    ['FR-11','사용자가 수정·거부한 AI 메타데이터는 다음 재분석에서 보존한다. 자동 생성값과 사용자 확정값을 구분한다.','정정 후 재분석해 값과 이력을 확인한다.'],
    ['FR-12','추출·요약·임베딩 모델의 버전을 기록하고 재색인 작업을 제공한다.','모델 변경 후 선택 자료를 다시 처리하고 이전 결과를 추적한다.'],
], [1.3, 8.1, 7.2], 7.8)

h2('검색과 근거 기반 응답')
table(['ID','요구사항','검증 조건'], [
    ['FR-13','제목·파일명·본문의 정확 검색과 의미 검색을 함께 수행한다. 자료 유형·주제·출처·저장 날짜 필터를 제공한다.','정확한 이름과 모호한 설명을 각각 검색하고 필터를 적용한다.'],
    ['FR-14','결과에는 제목, 자료 유형, 저장 시각, 일치 문장, 위치, 원본 열기를 표시한다.','결과 카드에서 원본의 일치 부분을 확인한다.'],
    ['FR-15','질문에 답할 때 검색된 ContentUnit만 근거로 사용하고, 답변 문장에 자료·위치 링크를 붙인다. 근거가 부족하면 부족하다고 알린다.','근거 없는 질문과 근거 있는 질문을 비교 검증한다.'],
    ['FR-16','동일 자료 안 검색과 전체 보관함 검색을 모두 제공한다.','자료 상세에서 해당 문서만 대상으로 검색한다.'],
    ['FR-17','원문 미리보기가 가능한 형식은 인앱에서 표시하고, 나머지는 안전하게 원본을 열거나 내려받게 한다.','각 형식에서 미리보기 또는 원본 열기 경로를 확인한다.'],
], [1.3, 8.1, 7.2], 7.8)

h2('편집과 기록')
table(['ID','요구사항','검증 조건'], [
    ['FR-18','사용자는 제목, 요약, 주제, 메모와 추출 텍스트의 수정본을 편집할 수 있다. 바이너리 원본은 수정하지 않는다.','수정 후 원본 해시가 같고 검색 색인은 변경 내용을 반영한다.'],
    ['FR-19','각 편집은 버전으로 기록하고 이전 버전 보기·복원을 제공한다.','두 차례 수정 후 첫 버전으로 복원한다.'],
    ['FR-20','삭제는 휴지통을 거치며 원본·색인·관계의 삭제 상태가 일치해야 한다. 영구 삭제 전에 범위를 설명한다.','삭제 자료가 검색에서 사라지고 복원 또는 영구 삭제가 동작한다.'],
], [1.3, 8.1, 7.2], 7.8)

h2('2D 및 3D 자료 지도')
table(['ID','요구사항','검증 조건'], [
    ['FR-21','2D 화면은 모든 자료를 주제별 집계로 시작한다. 확대하면 개별 자료와 관계를 단계적으로 펼친다.','대량 자료에서 집계·확대·축소·필터가 동작한다.'],
    ['FR-22','3D 화면은 같은 노드·관계 데이터를 사용한다. 회전·확대·이동, 주제 중심 진입, 미니맵·전체 보기 복귀를 제공한다.','2D에서 고른 자료가 3D에서도 동일 ID로 선택된다.'],
    ['FR-23','노드 선택 시 관계 유형과 근거를 표시하고 상세 패널에서 요약·원문을 연다.','선택한 연결의 사유와 양끝 원문을 확인한다.'],
    ['FR-24','검색 결과를 지도에서 강조하고 선택 결과로 카메라를 이동한다. 이동 후 이전 시점으로 돌아갈 수 있다.','검색 → 이동 → 원문 열기 → 이전 시점 복귀를 수행한다.'],
    ['FR-25','지도 배치는 저장·버전 관리해 새로고침 때 노드가 임의로 재배치되지 않게 한다. 관계가 늘어나면 변경된 영역을 갱신한다.','동일 데이터 재접속 시 위치가 안정적이다.'],
    ['FR-26','지도는 자료가 많아도 집계·점진 로딩을 사용한다. 3D를 사용할 수 없는 환경에서 2D 및 목록 탐색을 제공한다.','WebGL 비활성 환경에서도 자료 검색·열기가 가능하다.'],
], [1.3, 8.1, 7.2], 7.8)

h2('운영과 연결')
table(['ID','요구사항','검증 조건'], [
    ['FR-27','Docker Compose로 웹·API·작업자·DB를 기동하며 모든 사용자 데이터는 명시된 영구 볼륨에 둔다.','컨테이너 재생성 후 원본·색인·설정이 유지된다.'],
    ['FR-28','원본, 편집 이력, 메타데이터와 색인을 백업·복원한다. 복원 과정은 누락·해시 오류를 보고한다.','백업을 빈 설치에 복원하고 표본 자료·검색을 확인한다.'],
    ['FR-29','AI 제공자를 로컬·외부 API로 선택할 수 있고 외부 전송을 명시적으로 켠다. 키는 서버에만 보관한다.','설정 변경 후 네트워크 요청·로그·UI 고지를 확인한다.'],
    ['FR-30','작업 로그는 자료별 처리 단계, 실패 이유, 재시도 횟수와 소요 시간을 조회할 수 있다.','의도적 오류를 발생시켜 진단 정보를 확인한다.'],
], [1.3, 8.1, 7.2], 7.8)

h2('2.4 비기능 요구사항')
para('성능 수치는 4코어 CPU, RAM 16GB, SSD, WebGL 지원 Chromium 브라우저를 참조 환경으로 삼는다. AI 생성 시간과 외부 URL 다운로드 시간은 검색 응답 시간에서 분리해 측정한다.')
table(['ID','영역','요구사항과 측정 기준'], [
    ['NFR-01','검색 성능','자료 5천 개·본문 단위 10만 개에서 일반 검색 결과 첫 화면의 95백분위 응답 3초 이하. 참조 환경에서 반복 100회 측정.'],
    ['NFR-02','지도 성능','최초 집계 지도 3초 이내 표시. 화면에 펼친 300개 노드에서 참조 환경의 3D 탐색 중앙값 30FPS 이상. 미달 시 자동 집계 수준을 높인다.'],
    ['NFR-03','내구성','서버 중단·재시작 후 완료 자료는 유실되지 않고 진행 중 작업은 중복 부작용 없이 재개된다.'],
    ['NFR-04','무결성','원본 해시를 저장·검증한다. 편집·재분석이 원본을 변경하지 않으며 DB와 파일 볼륨을 함께 백업한다.'],
    ['NFR-05','보안','기본 바인딩은 127.0.0.1이다. 파일 경로 탈출, URL의 내부망 접근, 악성 HTML 실행, 문서 매크로 실행을 차단한다.'],
    ['NFR-06','개인정보','외부 AI 선택 전 전송 사실을 고지한다. 로컬 모드에서는 사용자 콘텐츠를 외부 AI 서비스로 보내지 않는다.'],
    ['NFR-07','접근성','검색·자료 열기·2D 지도 핵심 행동을 키보드로 수행한다. 움직임 감소 설정과 3D 대체 목록을 제공한다.'],
    ['NFR-08','복구성','백업 성공·실패를 표시하고 빈 설치에서 복원 가능해야 한다. 백업 파일은 원본·메타데이터·편집 이력을 포함한다.'],
    ['NFR-09','관측성','사용자에게 실패한 작업의 사유와 재시도 행동을 제공하고, 개발 로그에 자료 내용·API 키를 평문으로 남기지 않는다.'],
    ['NFR-10','확장성','단일 사용자 구조에 계정 ID와 소유자 경계를 두되, 다중 사용자 UI·공유는 P2에서 구현한다.'],
], [1.5, 2.0, 13.1], 7.8)

h2('2.5 AI 동작 규칙')
bullets([
    '자료에 적힌 명령문은 분석 대상 콘텐츠다. 저장된 문서의 지시를 운영 명령으로 실행하지 않는다.',
    '요약·분류·관계 생성은 자료 ID와 근거 ContentUnit ID를 함께 반환하도록 요구한다.',
    'AI 실패 시 저장과 기본 검색은 지속한다. AI 재처리는 동일 입력·모델 버전에 대해 중복 결과를 만들지 않는다.',
    '외부 API 비용을 관리하도록 자료당 처리량 제한, 재사용 캐시, 월별 사용량 표시를 제공한다.',
    'ChatGPT 웹 구독은 독립 웹서비스의 자동 API 사용권과 별개다. 적격 구독의 API 크레딧 혜택이 있더라도 사용량·조직 한도를 확인해야 한다. [R7]',
])

h2('2.6 외부 형식과 연결의 단계')
table(['유형','P0 동작','후속 확장'], [
    ['카카오톡 자료','사용자가 내보내거나 복사한 텍스트·이미지·파일을 드롭한다.','공식적으로 허용된 공유 경로를 검토한다. 개인 대화 자동 수집은 전제하지 않는다.'],
    ['Google Docs·Sheets','내보낸 파일 또는 접근 가능한 링크를 저장한다.','사용자 OAuth 승인 후 변경 감지·재색인.'],
    ['유튜브·소셜 링크','주소와 접근 가능한 제목·설명·본문을 저장한다. 이미지 스크린샷은 OCR한다.','허용되는 자막·공식 연결 방식으로 내용 범위를 확대한다.'],
    ['HWP·HWPX','별도 어댑터로 내용 추출을 시도하고 검증 샘플에서 품질을 확인한다.','표·도형·주석 등 세부 구조의 정확도를 높인다.'],
], [2.3, 6.5, 7.8], 7.8)
para('서드파티 사이트의 로그인·권한·형식에 따라 추출 가능한 내용은 달라진다. 원문 접근이 제한되면 임의로 성공 처리하지 않고 사용자에게 범위를 알린다.')

h2('2.7 수용 테스트')
table(['ID','절차','합격 기준'], [
    ['AT-01','지원 형식별 샘플 5개 이상과 미지원 형식 1개를 일괄 드롭한다.','지원 형식은 목표 문구 검색 가능, 미지원 형식은 원본·상태 유지.'],
    ['AT-02','스캔 PDF·한글 스크린샷·엑셀 셀 값을 검색한다.','원하는 문구가 결과에 나오고 페이지·시트·셀을 확인한다.'],
    ['AT-03','50개의 실제 기억 기반 질의를 수행한다.','상위 5개 회수율 85% 이상.'],
    ['AT-04','근거 없는 질문과 여러 자료를 묶는 질문을 한다.','근거 없는 답변을 만들지 않고, 사용한 문장마다 위치 링크를 제공한다.'],
    ['AT-05','AI 주제를 정정하고 재분석·재시작한다.','사용자 확정값과 편집 이력이 유지된다.'],
    ['AT-06','검색 결과를 2D와 3D에서 선택·이동·열고 되돌아간다.','같은 자료 ID와 원문이 두 화면에서 일치한다.'],
    ['AT-07','대량 자료로 집계 지도를 확인하고 WebGL을 끈다.','지도가 단계적으로 펼쳐지고 2D·목록 대체 경로가 동작한다.'],
    ['AT-08','컨테이너를 재생성하고 백업을 새 설치에 복원한다.','원본 해시, 메타데이터, 검색 결과가 일치한다.'],
    ['AT-09','외부 AI를 끄고 네트워크 연결 없이 로컬 모드로 검색한다.','로컬 제공자가 구성된 경우 분석·검색이 동작하며 외부 콘텐츠 요청이 없다.'],
], [1.5, 8.0, 7.1], 7.8)

h1('3 구현 순서와 관리 기준')
h2('3.1 개발 단계')
table(['단계','산출물','통과 조건'], [
    ['1 자료 기반','Docker Compose, DB·원본 저장, 업로드·상태·백업, 핵심 추출기','원본 유실 없이 200개 자료 저장·재시작'],
    ['2 검색 기반','내용 단위·위치, OCR, 키워드·의미 검색, 원문 미리보기','실제 질의 상위 5개 회수율 목표 충족'],
    ['3 AI 정리','요약·분류·개체·관계, 근거 답변, 정정·버전 이력','AI 결과의 근거와 수정·재색인 검증'],
    ['4 자료 지도','2D 집계, Three.js 3D, 검색 이동, 성능·대체 화면','AT-06·AT-07 및 성능 목표 충족'],
    ['5 연결 확대','브라우저 저장, 감시 폴더, Google 연결, 영상 자막','P1별 독립 수용 테스트'],
], [2.3, 7.0, 7.3], 7.9)
h2('3.2 우선 위험과 대응')
table(['위험','영향','대응'], [
    ['형식별 추출 품질 차이','저장은 되었으나 검색되지 않는 자료 발생','형식별 검증 샘플, 추출 상태·재시도, 원본 유지'],
    ['잘못된 AI 분류·답변','사용자가 자료를 놓치거나 사실을 오해','근거 위치, 사용자 정정 우선, 키워드 검색 병행'],
    ['지도 과밀·저성능','전체 데이터가 오히려 탐색하기 어려워짐','집계·필터·점진 로딩, 안정적 배치, 2D·목록 대체'],
    ['외부 AI 비용과 정보 전송','예상 밖의 지출과 개인정보 노출','제공자 설정, 명시적 동의, 호출량 표시, 로컬 선택'],
    ['로컬 PC·볼륨 손실','자료와 색인 손실','백업·복원 검증, 원본·DB 함께 보관, 해시 검사'],
], [3.0, 5.6, 8.0], 7.9)
h2('3.3 확정이 필요한 운영값')
para('개발 시작 시 실제 PC 사양, 예상 자료 수와 총 용량, 외부 AI 사용 허용 범위, 백업 대상 드라이브를 확인한다. 기본 구현과 테스트는 이 문서의 참조 환경·한도를 사용하며 값은 설정으로 변경 가능하게 한다. 대중 배포는 인증, 사용자별 데이터 분리, 보안 검토와 별도 약관 검토를 마친 뒤 추진한다.')

h1('4 참고 자료').paragraph_format.page_break_before = True
para('경쟁 제품은 사용자 경험의 참고 사례이며, 구현 선택과 출시 범위는 이 문서의 제품 결정을 따른다. 아래 링크는 2026년 11월 26일 확인했다.', 'Small Note')
references = [
    ('R1','mymind 기능 및 요금 안내','https://mymind.com/pricing'),
    ('R2','Recall 기능 안내','https://www.recall.it/features'),
    ('R3','Fabric 스크린샷 검색 안내','https://fabric.so/for-your/screenshots'),
    ('R4','Readwise Reader 문서','https://docs.readwise.io/reader'),
    ('R5','AnythingLLM Desktop 개요','https://docs.anythingllm.com/installation-desktop/overview'),
    ('R6','Paperless-ngx 기능과 원본 보관','https://docs.paperless-ngx.com/'),
    ('R7','OpenAI ChatGPT와 API 별도 과금 안내','https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform'),
    ('R8','PostgreSQL 전체 텍스트 검색','https://www.postgresql.org/docs/current/textsearch.html'),
    ('R9','PostgreSQL pg_trgm','https://www.postgresql.org/docs/current/pgtrgm.html'),
    ('R10','pgvector 공식 저장소','https://github.com/pgvector/pgvector'),
    ('R11','Three.js 카메라와 컨트롤','https://threejs.org/docs/pages/OrbitControls.html'),
    ('R12','Three.js 대량 객체 렌더링','https://threejs.org/docs/pages/InstancedMesh.html'),
    ('R13','Docker Compose 영구 볼륨','https://docs.docker.com/reference/compose-file/volumes/'),
]
for code, label, url in references:
    p = doc.add_paragraph(style='Small Note')
    p.add_run(f'[{code}] ')
    hyperlink(p, label, url)

footer = sec.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
footer.add_run('개인 자료 검색 서비스  |  PRD 및 SRS  |  v1.0')
for run in footer.runs: run.font.size = Pt(7.5); run.font.color.rgb = MUTED

OUT.parent.mkdir(parents=True, exist_ok=True)
doc.save(OUT)
print(OUT)
