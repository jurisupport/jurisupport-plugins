# JuriSupport

**Claude Code·Codex·Antigravity에서 사용하는** 한국 송무·기업 자문 워크플로우와 변호사 개인 프로필 완성 플러그인. 사건 인테이크부터 서면 정본 등록·PDF 추출까지 일관된 절차로 처리하고, 본인의 업무 경험과 자료를 바탕으로 스스로 읽고 활용할 수 있는 개인 프로필을 완성해 원하면 JuriSupport에도 올릴 수 있게 돕는다. 법원 전자제출 자체는 자동화하지 않으며, 사용자가 직접 수행한다.

## 무엇이 들어있나

### 스킬 (이 플러그인)
- **[advisory-protocol](skills/advisory-protocol/SKILL.md)** - 기업 자문 접수, 공개 현황 실사, 의견서·신구대조표와 의뢰인 후속 점검표 작성. [자문 모듈 사용 안내](docs/advisory-workflow-guide.md)
- **[advisory-audit](skills/advisory-audit/SKILL.md)** - 자문 문서의 7개 항목과 긴급 시정 후보를 확인한다. 검토본과 전달본은 별도 생성하며 자동 발송하지 않는다.
- **[shared-workspace](skills/shared-workspace/SKILL.md)** - 사무소 공동 기억, 사건별 업무 인계, 개인 스킬 동기화와 복원. Python 3.9 이상을 사용한다.
- **`/jurisupport:cold-start-interview`** - 사무소 플레이북 학습 (최초 1회). 의뢰인 호칭 규칙, 인용 표기 정책, 파일 포맷, 사건기록 저장 위치, CSV 사건 인덱스 경로 등을 인터뷰하여 `~/.jurisupport/playbook.md`를 채운다.
- **`/jurisupport:brief-protocol`** - 준비서면 작성 표준 절차 (intake → 사건기록 → 쟁점 → 교과서·판결 검증 → MD 초안 → 정본 등록 → PDF 추출까지의 오케스트레이션).
- **`/jurisupport:mock-hearing`** - 전문 모의변론. 제출 전 서면·사건이론을 청구권규범·요건사실·입증책임·항변/재항변·판결 유추/구별 순서로 재구성하고, JuriSupport·korean-law·법고을·legal-books·case-records·court-forms 등 가용 자원을 이용해 근거를 검증한 뒤 구조화된 평결(제출가능/보강/재구성/출구)과 보강 과제를 낸다. brief-protocol 인용 검증 통과 후 선택 단계로 연계.
- **`/jurisupport:case-index`** - CSV 한 파일(`_index.csv`)로 사건 목록·다음기일을 관리. JuriSupport MCP 미사용자용 정본, 또는 연동자의 백업·오프라인 뷰. list/get/add/update/close 명령 제공.
- **`/jurisupport:records-sync`** - 사건기록 폴더와 작성서류 폴더를 함께 읽어 `case-records` DB에 동기화. 기본값으로 주장서면·신청서면만 파싱해 의견서·준비서면 작성 시 과거 서면을 참고할 수 있게 한다.
- **`/jurisupport:complete-personal-profile`** - 변호사가 본인의 사건자료·작성서류·판결문을 바탕으로 직접 읽고 활용할 수 있는 개인 프로필을 완성한다. 원하면 JuriSupport에 올릴 수 있도록 이어서 정리한다.
- **`/jurisupport:upload-to-jurisupport`** - 변호사가 확인한 완성 프로필을 웹 동의 후 JuriSupport에 올린다. 공개 승인이나 노출 시작은 별도 검토 절차를 따른다.
- **`/jurisupport:legal-calc`** - 날짜·금액 계산기. 기간 만료일(민법 제157조·제159조~제161조, 형사소송법 제66조, 공휴일·대체공휴일 반영), 두 날짜 사이 일수, 구간별 이율의 이자·지연손해금을 계산식·근거 조문과 함께 출력한다. 기간의 길이·사건일·이율은 사용자가 확인해 넣는다. Python 3 표준 라이브러리만 사용.
- **`/jurisupport:privacy-consent-interview`** - 법률사무소 개인정보처리방침·선택 동의서(제3자 제공·민감정보·국외 이전, AI 활용 고지 포함) 초안을 문답으로 작성한다. 이미 답한 사실은 주제 단위 상태 파일(`privacy-intake/state.json`)에 고정해 다시 묻지 않고, 사건관리 프로그램·AI 등 외부 서비스의 약관·처리방침은 공식 자료를 직접 조사한다. 조사하지 못한 업체·국가·보유기간은 지어내지 않고 [미확인]으로 남기며, 주민등록번호·민감정보 처리 등은 법률 검토 항목으로 따로 보여준다.
- **`/jurisupport:promo-content`** - 판결 하나나 블로그 글 하나로 홍보 콘텐츠 묶음(블로그 글, 18~22문장 쇼츠 원고와 문장별 사실 대조표, 글자 없는 그림 프롬프트를 담은 컷시트, SNS 글·유튜브 제목·설명)을 만들고 변호사 광고 규정·AI 사용 공개·비밀유지 점검표를 붙인다. 영상 렌더링·게시는 하지 않는다.
- **`/jurisupport:explainer-video`** - promo-content 쇼츠 원고로 판결·법 개정 설명 애니메이션(세로 1080×1920)을 만든다. 사람 없는 배경과 크로마 초록 위 캐릭터를 따로 생성해 조각으로 오리고, 브라우저 캔버스 엔진으로 팔 동작·눈 깜빡임·보드 타이핑·빨간 X·날짜 카드·숫자 카운터·화면 전환을 내레이션 어절 시각에 맞춰 움직인다. 시작할 때 Python·Pillow·numpy·Playwright 브라우저·ffmpeg·한글 글꼴·API 키를 점검하고 없으면 설치를 안내한다. 그림·음성 생성(유료)은 승인 후 진행. 설정: [docs/setup-explainer-video.md](docs/setup-explainer-video.md)
- **`/jurisupport:narration-shorts`** - promo-content 쇼츠 원고(18~22문장)로 내레이션형 세로 쇼츠(사실적 장면 그림, 직접 찍은 영상 조각, 배경음악)를 만든다. 환경 점검·설치 안내는 explainer-video와 같다. 설정: [docs/setup-narration-shorts.md](docs/setup-narration-shorts.md)
- **`/jurisupport:case-number-verify`** - 서면·AI 초안에 인용된 판결 사건번호가 실제로 있는지 대법원 사법정보공개포털 「허위 사건번호 확인」으로 확인한다. 자동입력방지 숫자는 사용자가 직접 넣는다. 존재 여부만 보는 1차 선별 도구이며, 인용 오류·취지 왜곡·지어낸 판시 문장은 판결 전문 대조로 확인한다. Node.js 18+·Google Chrome 필요.
- **`/jurisupport:nts-taxlaw-search`** - 국세청 국세법령정보시스템에서 사전답변·질의회신·과세기준자문·불복 결정(과세적부·이의신청·심사·심판)·조세 판례·헌재 결정을 검색하고 본문을 읽는다. 문서번호(예: 조심2016서4361)로 바로 찾을 수 있다. 로그인·인증키 불필요, Python 3 표준 라이브러리만 사용. 정식 API가 아니라 사이트 화면의 요청을 이용하므로 사이트 개편 때 갱신이 필요하다.
- **`/jurisupport:offline-law-fallback`** - 법제처 OC 키 발급 전 시연·실습용 오프라인 법령 전문 스냅샷. 헌법, 민법, 민사소송법, 형법, 형사소송법, 상법, 주요 특별형법을 포함한다. 실제 제출 전에는 온라인 재검증 필수.

### 참조하는 공개 인프라
- **korean-law MCP** - 법령·판결 실존 확인 (정식 1차 검증 경로, 법제처 OC 필요)
  - `search_law`, `get_law_text` - 법령
  - `search_decisions(domain="precedent")`, `get_decision_text` - 판결. 구형 서버는 실제 제공되는 도구의 스키마에 맞춰 같은 검증을 수행
- **offline-law-fallback** - OC 발급 전에도 설치·강의·실습을 진행하기 위한 플러그인 내장 법령 전문 스냅샷. 판례는 포함하지 않으며, 실제 사건 제출 전에는 `korean-law` MCP 또는 국가법령정보센터로 최신 조문을 재검증한다.
- **beopgoeul-search 스킬** - 법고을(대법원도서관 lx.scourt.go.kr) 무료 공식 판결 검색 (2차 검증, korean-law에서 못 찾았을 때)
- **로컬 파일 시스템** - 초안·정본 모두 Markdown 파일로 저장 (기본값)

### 경량 대안: CSV 사건 인덱스 (배포본 포함)

JuriSupport를 쓰지 않는 사용자는 `case-index` 스킬로 CSV 한 파일에 사건 목록을 유지할 수 있습니다. 컬럼: `사건번호,법원,사건명,의뢰인,상대방,진행단계,다음기일,비고`. 엑셀로 직접 열어 편집해도 되고, Python 3이 있으면 헬퍼 스크립트로 add/update/close 가능. 콜드스타트에서 경로를 설정합니다 (기본 제안: `<로컬 동기화 폴더>/_index.csv` 또는 `~/사건/_index.csv`).

### 개인 프로필 완성

`/jurisupport:complete-personal-profile`은 송무 작업과 별개로, 변호사가 본인의 프로필을 완성하기 위한 도구입니다. "앞으로 어떤 질문을 한 의뢰인을 만나고 싶은지", "어떤 사건을 더 받고 싶은지", "어떤 강점은 공개해도 괜찮고 어떤 표현은 피해야 하는지"를 정리합니다. 완성된 프로필은 자기소개, 홈페이지·블로그 소개글, 상담 분야 점검, 앞으로 받을 사건 방향 정리에 활용할 수 있습니다.

원하면 완성한 프로필을 JuriSupport에 올릴 수 있습니다. 먼저 JuriSupport 웹에서 가입·로그인 후 `/lawyer-search/profile/consent` 동의 페이지를 완료해야 합니다. 시작 URL은 `https://jurisupport.com/signup?redirect=/lawyer-search/profile/consent` 입니다.

JuriSupport에 올린 프로필은 의뢰인이 상담 가능한 변호사 목록을 볼 때, 의뢰인의 질문과 변호사 프로필의 상담 분야·강점이 얼마나 가까운지에 따라 노출에 반영됩니다. 이 스킬은 프로필을 자동 공개하거나 의뢰인을 배정하지 않습니다. 원본 사건기록 파일은 자동 업로드하지 않고, 변호사가 확인한 프로필 내용만 선택적으로 올립니다. 웹 동의가 없으면 업로드가 거절됩니다.

### 권장 통합: JuriSupport MCP

문서·증거·할일·기일을 한 곳에서 관리하려면 [**JuriSupport**](https://jurisupport.com) 연동을 권장합니다. 한국 변호사·법무법인 전용 사건 관리 SaaS이며, MCP를 통해 다음을 자동화합니다:

- 사건·의뢰인·상대방·증거 통합 관리
- 서면 정본 보관 + 자동 버전 히스토리 (`create_legal_document`, `update_legal_document`)
- PDF 추출 (`export_document_pdf`)
- 할일·기일·연락 이력 추적
- 사건 간 관계 그래프

**연동 시 흐름 변화**:
| 단계 | JuriSupport 미연동 (기본) | JuriSupport 연동 |
|---|---|---|
| 정본 보관 | 로컬 MD 파일 | JuriSupport 문서 (source of truth) |
| 등록 전 편집 | MD 파일 | MD 파일 |
| 등록 후 편집 | MD 파일 (계속) | **JuriSupport에서 직접 편집** (`inline_edit_legal_document` 등). MD에서 별도 수정 금지 |
| PDF 추출 | 사용자 수동 | `export_document_pdf` 자동 |

연동 방법: [jurisupport.com](https://jurisupport.com) 가입 → MCP 토큰 발급 → 사용하는 호스트의 MCP 설정에 추가. 토큰은 개인 설정에만 저장하고 배포 파일에 넣지 않습니다.

### 사용자 로컬 확장 (Optional, 배포본에 포함 안 됨)
사용자 개인 계정·DB에 묶인 자원. **설치되어 있으면 자동 활용, 없으면 자동 스킵**:
- **case-records** (글로벌 스킬) - 과거 사건 DB 하이브리드 검색
- **[legal-books](https://github.com/jurisupport/legal-books)** (별도 플러그인) - 교과서 DB 검색. 설치 방법과 호스트 지원은 별도 저장소에서 확인
- **Google Workspace CLI 또는 연결 도구** - 사용자가 선택한 계정의 캘린더·Gmail·Drive. 이 플러그인의 설치 필수 조건은 아님

> 위 항목들은 사용자가 별도로 설정해야 작동합니다. 플러그인은 이들의 부재를 감지하고 graceful하게 동작합니다.

## 권장 모델 설정

모든 스킬은 현재 **Claude Code 또는 Codex** 세션의 모델과 추론 설정을 그대로 상속한다. 스킬마다 모델을 고정하거나 별도 라우터를 두지 않는다.

### Claude Code

Opus 5/high를 기본으로 쓸 때는 사용자 설정 `~/.claude/settings.json`에 아래 키를 **기존 설정과 병합**한다. 플러그인은 이 파일을 자동으로 덮어쓰지 않는다. Opus 5에는 Claude Code 2.1.219 이상이 필요하다.

```json
{
  "model": "opus",
  "effortLevel": "high"
}
```

Fable은 가장 어려운 작업을 새 세션에서 한 번만 실행할 때 선택한다.

```bash
claude --model fable --effort high
```

현재 세션 안에서 effort를 자주 바꾸지 않는다. 자세한 내용은 [Claude Code 모델 설정](https://code.claude.com/docs/en/model-config)과 [effort 문서](https://platform.claude.com/docs/en/build-with-claude/effort)를 참조한다.

### Codex

Codex에서 선택한 GPT-6 Astra 또는 GPT-5.6 Sol과 추론 설정을 그대로 사용한다. Claude 설치·계정·모델은 필요하지 않으며, 플러그인이 사용자 기본 모델을 변경하지 않는다. 두 모델의 세션별 가용 여부는 해당 계정과 Codex 버전에서 확인한다.

모든 스킬은 [공통 실행 규칙](references/runtime.md)을 먼저 읽는다. 질문 도구·파일 경로·MCP 도구는 현재 호스트의 실제 기능에 맞추며, 이미 승인된 초안·검증·출력 작업은 중간 승인을 반복하지 않고 진행한다. 대화형 모의변론과 단계별 검토를 요청한 경우에는 질문과 답변 순서를 유지한다.

설치/계정 연결 성공과 모델별 업무 완료 검증은 별개다. 검증 방법과 한계는 [호환성 검사](#호환성-검사)를 참조한다.

## 사무소별 로컬 플레이북 (Template/Instance 분리)

이 플러그인은 **공개 배포 템플릿**과 **사용자 로컬 인스턴스**를 분리한다:

| 파일 | 역할 | git 추적 |
|---|---|---|
| `CLAUDE.md.example` | 공개 배포본. 모든 개인정보는 `<placeholder>` 형태 | ✅ 커밋됨 |
| `~/.jurisupport/playbook.md` | 콜드스타트로 채운 사용자 운영 규칙 | 플러그인 저장소 밖 |
| 플러그인 루트 `CLAUDE.md` | 이전 버전의 로컬 인스턴스. 최초 실행 시 복사하는 마이그레이션 원본 | ❌ `.gitignore` |

플러그인 루트 `CLAUDE.md`는 자동 컨텍스트로 로드되지 않는다. 플레이북이 필요한 스킬은 시작할 때 canonical 경로를 명시적으로 읽으며, 없으면 필요한 설정만 확인하거나 콜드스타트를 실행한다. 명시적인 단발성 작업에 불필요한 전체 인터뷰를 강제하지 않는다. 적용 규칙:
- 법령 인용 시 `korean-law` MCP로 실존 확인 (필수)
- 판결 인용은 `korean-law` MCP의 현재 판결 검색 도구가 1차 검증, 법고을(`beopgoeul-search`)이 2차 검증
- 직접인용(" ")은 원문과 글자 단위로 일치, 아니면 간접인용
- 출처 표기 필수 (저자, 서명, 페이지)
- 소송서류 MD는 사람이 읽기 쉬운 본문을 우선하며, 필요 시 상단 `<!-- jurisupport ... -->` 힌트 태그로 서면유형·출력형식·JuriSupport 등록 의사를 적는다. 이는 개발 문법 요구가 아니라 변환 보조 정보다.
- 서면 제출은 사용자 명시 허락 후 (전자서명·전자제출 직전 정지)

`~/.jurisupport/playbook.md`는 플러그인 저장소 밖에 두는 일반 로컬 파일이며 암호화된 보안 저장소는 아니다. 운영체제 계정과 디스크의 접근 권한을 그대로 따른다.

## 설치

### Claude Code에서 플러그인만 설치

```bash
# 마켓플레이스 등록
/plugin marketplace add ~/jurisupport-plugins

# 플러그인 설치
/plugin install jurisupport@jurisupport-plugins

# korean-law MCP 설치 (법령·판결 정식 1차 검증, OC 발급 후)
# OC 발급 전 실습은 /jurisupport:offline-law-fallback 사용
/plugin marketplace add chrisryugj/korean-law-mcp
/plugin install korean-law@korean-law-marketplace

# 사무소 플레이북 학습 (템플릿 또는 레거시 CLAUDE.md를 ~/.jurisupport/playbook.md로 복사 후 인터뷰)
/jurisupport:cold-start-interview
```

### Codex에서 플러그인만 설치

Codex CLI가 설치된 환경에서 저장소 루트를 등록한다. 이미 저장소를 내려받았다면 첫 두 줄은 생략한다.

```bash
git clone https://github.com/jurisupport/jurisupport-plugins.git
cd jurisupport-plugins
codex plugin marketplace add .
codex plugin add jurisupport@jurisupport-plugins
```

새 Codex 작업에서 다음처럼 요청한다:

> JuriSupport 콜드스타트로 사무소 플레이북을 설정해줘.

> JuriSupport 준비서면 작성 프로토콜로 이 자료의 초안을 작성하고 인용 검증까지 해줘.

플러그인에는 16개 스킬, 공통 실행 규칙, 플레이북 템플릿, CSV 사건 인덱스 프로그램, 오프라인 법령 스냅샷이 포함된다. **플러그인 설치는 저장소의 `install.sh`를 자동 실행하지 않는다.** 외부 MCP·보조 검색 프로그램·서적/사건 DB는 별도다. 없어도 로컬 자료로 가능한 작업은 진행하지만, 확인하지 못한 법률 근거를 검증 완료로 표시하지 않는다.

### 보조 스킬과 함께 설치

저장소 루트에서 선택한 호스트로 설치한다:

```bash
bash install.sh --host codex
bash install.sh --host claude
bash install.sh --host both
```

Codex 설치는 Claude를 호출하지 않는다. 이 보조 스킬 설치 경로에는 Codex CLI·Node.js가 필요하며 bootstrap이 준비한다. 기존 마켓플레이스가 있으면 등록된 소스를 유지한다. 개발 중인 다른 로컬 소스로 바꾸려면 먼저 현재 등록 소스를 확인한다. Codex 보조 스킬 위치는 `CODEX_HOME`이 설정되어 있으면 그 아래 `skills`, 아니면 `~/.codex/skills`다. 프로그램·DB가 필요한 보조 기능은 설치 결과에 안내된 선택 설치를 진행한다.

법령·판결의 온라인 검증이 필요하면 `korean-law`를 해당 호스트의 MCP 설정에 연결한다. Codex 설정에서도 실제 서버 실행 명령과 `LAW_OC`를 사용하며 Claude 마켓플레이스 명령을 실행하지 않는다. 사용자 키는 배포본에 넣지 않는다.

기존 서버 설정이 있는데 호출이 실패하면 인증·만료·필수 프로그램부터 확인한다. 설치 목록에 보이는 것만으로 실제 연결 성공을 판정하지 않는다.

### 업데이트

Claude Code는 `/plugin marketplace update jurisupport-plugins`로 갱신하고 호스트 안내에 따라 플러그인을 다시 로드한다. Codex에서 **Git URL로 등록한 마켓플레이스**는 다음처럼 갱신한다:

```bash
codex plugin marketplace upgrade jurisupport-plugins
codex plugin add jurisupport@jurisupport-plugins
```

로컬 경로(`marketplace add .`)로 등록했다면 `marketplace upgrade`를 실행하지 않는다. 해당 저장소의 코드를 먼저 갱신하고 `codex plugin add jurisupport@jurisupport-plugins`를 실행한다. 업데이트 후 새 Codex 작업에서 확인한다. 사무소 플레이북·계정·토큰은 플러그인 캐시 밖의 사용자 설정을 유지한다.

### 호환성 검사

저장소 루트에서 실행:

```bash
python3 tests/host_compatibility_test.py
bash tests/plugin_prompt_defaults_test.sh
bash tests/mock_hearing_legal_reasoning_test.sh
bash tests/offline_law_fallback_test.sh
```

인증된 최신 Codex CLI에서 가상 자료로 모델 실행을 검사하려면 다음 선택 검사를 실행한다 (모델 사용량 발생):

```bash
python3 tests/model_compatibility_smoke.py --output-dir .omx/reports/compatibility
```

이 검사는 사용자 설정과 외부 MCP를 사용하지 않는 읽기 전용 환경에서 가상 CSV 조회·도구 선택·동의 경계를 확인한다. 설치된 CLI가 새 모델을 거절하면 CLI를 업데이트한 뒤 다시 실행한다. 이번 검증 결과와 한계는 [호환성 확인 기록](COMPATIBILITY.md)에 기록한다.

검사는 매니페스트·동봉 참조·모델 상속·안전 경계를 확인하고, Claude 폴더가 없는 공백 포함 임시 경로에서 CSV 헬퍼를 실행한다. 별도의 설치 검사는 가짜 호스트 명령으로 Codex 전용·Claude·공동 설치 경로를 확인한다. 이런 검사는 실제 Windows 설치나 모든 모델·법률 업무의 정확성을 보증하지 않는다.

Claude용 데이터 보호 Hook은 Claude 도구 규약용이다. Codex에 같은 Hook이 설치·작동했다고 표시하지 않으며 Codex의 자체 권한·승인 정책과 공통 개인정보 처리 규칙을 적용한다.

### 정책 변경 시

```bash
/jurisupport:cold-start-interview
# → 기존 ~/.jurisupport/playbook.md 감지 → "기존 값 유지 / 전체 재설정 / 특정 섹션만 갱신" 선택
```

### 개발자가 git에 push할 때

```bash
# 공개 템플릿만 커밋
git add CLAUDE.md.example
git commit -m "Keep the public playbook aligned with supported workflows"
```

⚠️ **레거시 `CLAUDE.md`나 `~/.jurisupport/playbook.md`를 git에 커밋하지 말 것.** 개인정보 노출 위험.

## 버전

0.3.2 - 기준일별 법령·별표와 공정위 원문 대조, 교체 범위·단서·역할 비교, 기존 도식화 의견서 전달본 분리 및 다쪽 A4 검사.

0.3.1 - 민원에 따른 선별 환불 권고와 해당 방침의 폐기 권고를 구분하고, 여러 줄에 걸친 법 적용 배제 및 판매 종료 후 취소 제한 안내를 점검한다.

0.3.0 - 기업 자문 작성과 전달 전 점검, 의뢰인 준비자료 접수 및 도식화 문서 생성. 웹 연계는 해당 서버 버전에서 지원한다.

0.2.28 - 계정별 동기화, 오프라인 복구, 스킬 검토 대기, 사무소 선택 공유. 별도 서버 적용이 필요하다.

0.2.27 - 공동 메모리·사건 인계·개인 스킬 공유, Antigravity 설치 지원, 모의변론 자료 분리. [사용법](skills/shared-workspace/SKILL.md)

0.2.26 - nts-taxlaw-search 추가(국세법령정보시스템 세법해석례·심판례·판례 검색과 본문 조회, 문서번호 정확 일치 조회, 오프라인 회귀 시험)
0.2.25 - explainer-video 조각 도구를 python3 -I로 실행할 때 같은 폴더 모듈을 못 찾던 문제 수정
0.2.24 - explainer-video를 조각 애니메이션으로 교체(배경·캐릭터 분리 생성 → 크로마키·부위 측정 → 캔버스 엔진 렌더, 장면 정의 scene.json, 어절 앵커 타이밍, 효과음 합성, 환경 점검에 numpy·Playwright 추가)
0.2.23 - case-number-verify 추가(판결 사건번호 존재 확인, 캡차는 사용자가 입력, 1차 선별용 경고)
0.2.22 - 영상 스킬 자막·정보판 줄바꿈을 낱말 단위로(사건번호·마침표가 줄 중간에서 끊기지 않게)
0.2.21 - 0.2.19(privacy-consent-interview example-v1)와 0.2.20(영상 스킬) 병합
0.2.20 - explainer-video·narration-shorts 추가(컷시트 → 음성·그림·정보판·자막 조립, 환경 점검 check_env.py, 영상 설정 안내 페이지 3종, 무료 시험 경로)
0.2.19 - privacy-consent-interview 예시 사무소 구성(example-v1) 추가: 법률사무소 1곳의 구성을 비교 기준으로 보여주고 다른 점만 받아 질문을 1~2회로 줄임, 서비스 조사 카탈로그·공개용 문서 틀 동봉, 회귀 사례 R13~R16
0.2.18 - promo-content 추가(판결·블로그 글 → 블로그·쇼츠 원고·사실 대조표·컷시트·배포 글, 광고·AI 공개·비밀 점검표)
0.2.16 - legal-calc 초일 산입 예외(0시 시작, `--include-first`) 안내 보강과 시험 1건 추가
0.2.15 - privacy-consent-interview 추가(개인정보처리방침·동의서 문답 작성, 주제 키 상태 파일로 재질문 방지, 공식 자료 조사, 회귀 사례 R1~R12)
0.2.14 - legal-calc 추가(기간 만료일·일수·이자·지연손해금 계산, 공휴일 동봉 자료, 오프라인 회귀 시험)
0.2.13 - 콜드스타트 자유 입력·질문 분리, Windows korean-law 설정 메뉴·CLI 자동 탐색, 로컬 브라우저 확인·신규 가입·새 세션 검증 안내
0.2.12 - Claude/Codex 독립 설치, 공통 실행 규칙, 현재 판결 도구 스키마, 승인 범위 상속 및 동봉 경로 검증
0.2.11 - Opus 5/high 세션 상속 안내, canonical 플레이북 경로와 비파괴 마이그레이션, 프롬프트 중복 정리
0.2.9 - mock-hearing 법적 사고 프로토콜 강화(청구권규범 카드, 입증책임 지도, 항변·재항변 트리, 판결 유추·구별 메모, 보강 절차 연계)
0.2.8 - OC 발급 전 시연·실습용 오프라인 법령 전문 폴백 추가(헌/민/형/상법, 소송법, 주요 특별형법)
0.2.7 - 개인 프로필 설명을 사용자 친화적 문구로 정리
0.2.6 - 프로필 업로드 전 웹 동의 절차 반영
0.2.5 - 개인 프로필 완성 및 선택적 JuriSupport 업로드 스킬 추가
0.2.4 - 소송문서 Markdown 작성 규칙과 JuriSupport 힌트 태그 보강
0.2.3 - mock-hearing 추가, 구상 단계 자료 확인, §5 인덱스 보강
0.2.0 - 서면 작성 규칙·서면 유형·JuriSupport 순서 규칙 보강
0.1.0 - 프로토타입 (2026-05-15)

## 제작

쥬리서포트 (admin@jurisupport.com)
