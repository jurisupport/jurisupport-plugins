# 자문 모듈 사용 안내

## 업무별 시작 문장

- 기존 초안 검토는 “advisory-audit로 약관 원본과 변경 후 전문을 비교해 줘. 단서와 정의어가 사라졌는지 확인해 줘.”
- 새 자문은 “advisory-protocol로 제공한 계약과 자문 준비자료를 읽고 검토 범위와 확인할 사실을 정리해 줘.”
- 의뢰인이 스스로 준비할 때는 별도 무료 패키지 jurisupport-advisory-prep의 오프라인 점검표를 사용한다. 의견서 첨부용 checklist.html은 검토 후 실행 과제다.

## 로컬 접수

설치한 플러그인 루트에서 확인한 Python 3.9 이상으로 실행한다. 경로에 공백이 있으면 따옴표로 감싼다. 작업 자료는 플러그인 설치 폴더와 공개 저장소 밖에 둔다.

```sh
python3 -I -B tools/advisory/intake.py --packet "advisory-intake.json"
python3 -I -B tools/advisory/intake.py --packet "advisory-intake.json" --matter "matters/A-001"
python3 -I -B tools/advisory/intake.py --rebuild-index "matters"
```

첫 명령은 파일을 검사하고 질문별 답과 준비자료를 반환한다. 두 번째는 선택한 자문 건의 advisory-matter.json에 보관한다. 같은 제출본은 unchanged, 후속 버전은 pending으로 표시된다. 변경분을 검토한 후 같은 명령에 `--accept-revision`을 붙이면 기존 이력을 보존하면서 새 버전을 추가한다. 별도의 새 packetId는 새 제출로 취급한다. 같은 로컬 건은 한 번에 한 명이 수정한다.

세 번째 명령은 하위 건별 정본에서 요약 CSV를 다시 만든다. 이 도구가 관리하는 폴더에서만 실행한다. CSV를 직접 수정한 값은 사라진다. 문항 답변의 unknown은 모름, unanswered는 미응답이다. 둘 다 ‘아니오’로 바꾸지 않는다. 패킷 URL을 자동 방문하거나 첨부 원본을 내려받지 않는다.

## 작성과 검사

[작성 절차](../skills/advisory-protocol/SKILL.md)와 [자가점검](../skills/advisory-audit/SKILL.md)을 순서대로 적용한다. [판정표](../references/advisory-rubric.md)에서 실제 자료에 맞는 옵션을 선택한다. 자동 검사 통과, 변호사의 판단, 게시 승인은 따로 기록한다.

- [법령·제재 원문 대조](../references/advisory-authorities.md)는 기준일에 해당하는 원문을 읽어 차수별 금액, 인용 위치와 누락 후보를 확인한다.
- [교체 문안 검사](../references/advisory-clauses.md)는 신구대조표에서 기준 조문을 추출하고 변경 범위에 따라 전체 또는 일부를 조립한다.
- [기존 HTML 이전](../skills/advisory-protocol/assets/migrate-opinion.md)은 검토본과 전달 후보를 별도로 다시 만든다. 인수용 검사는 새 출력 폴더에서 `python3 -I -B tools/advisory/render_check.py "출력 폴더" --strict-pdf`로 실행한다. Chrome과 로컬 pdfinfo·pdftotext가 필요하다. 지문 계산 방식이 바뀐 기존 검토 기록은 새로 생성한다.

실제 자료 없이 인쇄를 시험하려면 다음 예제를 사용한다. 파일을 새 폴더에 생성한다.

```sh
python3 -I -B tools/advisory/render_opinion.py skills/advisory-protocol/assets/opinion-example.json --out demo-01
python3 -I -B tools/advisory/render_check.py demo-01 --pdf
```

| 파일 | 취급 방법 |
|---|---|
| review.html | 내부 검토 전용이다. 미리보기 토글을 눌러도 파일에 내부 기록이 남는다. |
| client.html, client.pdf | 검토본과 따로 생성한 의견서 전달 후보다. 실제 출력과 승인 버전을 확인한다. |
| checklist.html, checklist.pdf | 담당자별 조치와 확인 자료를 정리한 후속 점검표다. |
| client.json | 웹 전달 탭에 불러올 제목·본문·도식이다. 의뢰인이 작성한 자문 준비자료와 구별한다. |

## 웹·MCP 연동

자문 유형을 지원하는 서버에서 진행 중 사건을 선택한다. 해당 사건 의뢰인에게 연결한 자문 질문지에 프리셋을 조합하고 PIN과 기한을 설정한다. 링크 발급은 연락을 보내지 않는다. 인증된 담당 변호사는 접수할 최종 제출 버전과 수신자를 확인하고 가져온다. 버전 충돌이 나면 최신 내용을 먼저 읽는다.

검토를 마친 전달 후보는 사건의 자문 전달 탭에서 client.json을 불러온다. 의뢰인과 각 요청의 회신기한, 내부 재확인일을 구분한다. 승인하면 요청별 내부 확인 할일이 생긴다. 게시하려면 승인된 최신 버전에 별도로 6~8자리 PIN과 만료일을 설정한다. 링크와 PIN은 분리해서 관리한다. 링크·PIN 보유만으로 상대방의 실제 신원을 증명할 수 없다. 수정하면 새 버전을 승인해야 하며 이전 공개본을 즉시 차단하려면 폐기한다.

구버전 서버 또는 웹 미연결 시 로컬 사본으로 진행한다. 미연결 작업을 등록·발송 완료로 표시하지 않는다. 실사 자료·계약서·비밀값과 원문을 공동 기억이나 플러그인 배포 파일에 넣지 않는다.
