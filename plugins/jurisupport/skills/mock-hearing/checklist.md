#### 0.5-1. 자료 경로 가용성 확인

질문 정확도는 어떤 자료를 실제로 쓸 수 있느냐에 달렸다. 자료 확인 전에 한 번에 점검하고 사용자에게 보고한다.

| 자료 | 점검 방법 | 사용 불가 시 |
|---|---|---|
| JuriSupport MCP | 이 세션 도구 목록에 존재하는지 | 없으면 로컬 파일·CSV 인덱스로 진행 |
| case-index | `../case-index/case_index.py` (현재 스킬 폴더 기준) 또는 설정된 `_index.csv` 존재 | 사건번호·의뢰인명 매핑을 사용자에게 확인 |
| case-records | `~/case-records/` toolkit 또는 검색 서버 존재 | 유사 사건 검색 스킵 |
| legal-books (교과서) | `curl -s --max-time 5 http://localhost:8766/health` | 서버 실행 요청. 못 켜면 "통설/반대견해 미확인" 명시 |
| korean-law MCP (법령·판결 1차) | 이 세션 도구 목록에 존재하는지 | 없으면 조문 실존확인·반대판결 1차 검색 불가, 사용자에게 알림 |
| offline-law-fallback (법령 실습 폴백) | 플러그인 내 `offline-law-fallback/references/statutes/INDEX.md` 존재 | OC 발급 전 실습에서는 WebSearch 대신 이 스냅샷을 우선 사용. 실제 제출 전 온라인 재검증 필요 |
| beopgoeul (판결 2차) | `~/jurisupport-beopgoeul/` toolkit 존재 | 없으면 2차 검색 스킵 |
| court-forms | `~/court-forms/` DB 또는 `toolkit/court-forms` 존재 | 절차 양식 링크 없이 과제만 제시 |

> **누락 보고 원칙**: 사용할 수 없는 경로가 있으면 "그 경로는 확인하지 못했고, 해당 질문은 일반화한다"를 반드시 보고한다. 정확도 한계를 숨기지 않는다.
