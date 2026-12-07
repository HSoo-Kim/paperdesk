---
name: paperdesk-agy
description: After the main agent has selected papers and saved verified PDFs, hand extraction, detailed-summary drafting, PDF verification and PaperDesk delivery to the Antigravity CLI (agy), then report the result. Use for daily summaries and weekly recommendations when the user has chosen to delegate writing to agy.
example-prompt: 오늘 저장한 논문 2편의 상세 요약을 paperdesk-agy로 agy에 맡기고 결과를 알려줘.
---

# PaperDesk 요약 작성을 agy에 맡기기

`scripts/...` 경로는 이 `SKILL.md`가 있는 스킬 폴더 기준이다(예: `.agents/skills/paperdesk-agy/scripts/`). `paperdesk-handoff` 스킬이 같은 스킬 폴더에 있어야 한다.

## 역할 분담

- 메인 에이전트는 논문 검색·선정, 원본 PDF 저장, 제목·DOI 확인, 중복 대조, 실행 파일 작성, 결과 확인과 채팅 알림만 맡는다.
- 추출, 초안, 원문 대조·확정, PaperDesk 전달과 수신 확인은 agy가 맡는다. 메인 에이전트는 요약 본문을 직접 고치거나 따로 전달하지 않는다. 그래야 독립 검증 세션의 의미가 남는다.
- 모델은 사용자가 정한다. 메인 에이전트 모델은 OpenBot 설정에서 고르며 Claude를 권장한다. agy 모델은 환경 변수 `PDAGY_MODEL`로 정한다. 사용자가 정하지 않은 모델을 임의로 바꾸지 않는다.

## 절차

1. 후보 논문을 고르고 PDF를 저장한다. 저장한 PDF의 제목과 DOI가 공식 기록과 맞는지 확인한다.
2. 실행 파일(JSON)을 쓴다. 형식은 `README.md`의 「실행」 절과 `scripts/paperdesk_agy.py` 머리말을 따른다. 저장 마감이 있으면 `deliverBy`(KST `HH:MM`)를 넣는다. 주간 추천에서 기존 요약을 재사용하거나 원문을 얻지 못한 편은 `reuse` 또는 `noPdf`와 함께 `reason`, `tags`를 직접 넣는다.
3. `python -X utf8 scripts/paperdesk_agy.py --manifest <파일>`을 실행한다. 논문 한 편에 약 25분이 걸리므로 백그라운드로 실행하고 끝날 때까지 기다린다.
4. 출력 JSON을 확인한다.
   - `delivery.status`가 `delivered`이고 `receiptStatus`가 `success`인지 본다. `queued`이면 PaperDesk가 꺼져 있는 것이니 상태를 알린다.
   - 논문별 `problems`, `unresolved`, `failReason`을 확인한다.
   - `allSessionsCleaned`와 `workFilesRemoved`가 `true`인지 확인한다. 아니면 남은 범위를 알린다.
5. 채팅에 알린다. 논문마다 제목(`deepLink` 링크)과 `calendar`의 분야·주제·방법론을 적는다. 방법론이 여러 개이면 하위 글머리로 적는다. 실패한 편은 사유를 적는다.

## 하지 않는 일

- agy 실행 중 작업 폴더의 초안이나 확정본을 고치지 않는다.
- 결과 JSON에 없는 검증 결과를 지어내지 않는다. 확인하지 못한 항목은 그대로 알린다.
- 같은 회차를 두 번 전달하지 않는다. 다시 보내야 하면 새 `runId`를 쓴다.
