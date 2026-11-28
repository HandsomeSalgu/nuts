# 프로젝트 규칙 (AI 에이전트 · 팀원 공통)

모바일 매니퓰레이터 팀 프로젝트. 이 파일은 매 세션 시작에 읽히므로 짧게 유지한다.
파트별 규칙은 각 파트 폴더의 `CLAUDE.md`를 따른다.

## 명령

- 검사: `make check` (make가 없으면 `sh scripts/check.sh`) — **작업을 끝내기 전에 반드시 통과시킨다.**
  통과 출력을 근거로 보여주고, 실행하지 않은 채 "됐다"고 말하지 않는다.
- 훅 활성화(clone 후 1회): `git config core.hooksPath .githooks`
- 파트별 검사는 `scripts/check.d/<파트>.sh` 로 추가하면 `make check`에 자동 포함된다.

- AI 활용 규칙(세션, 프롬프트, 검증, 리뷰 깊이): `Docs/AI_GUIDE.md`
- 안전 코드 경로는 `.claude/safety-paths.txt` — 이 경로의 파일은 hook 이 편집을 막는다.

## Git 규칙 (자세한 내용: `Docs/GIT_CONVENTION.md`)

- 브랜치: `타입/PROJ-번호-영문-요약` (예: `feat/PROJ-123-odom-publisher`)
- 커밋 제목: `[PROJ-번호] 타입(범위): 무엇을 했는지`
  - 타입: feat, fix, hotfix, refactor, docs, chore
  - 범위: base, arm, nav, sensor, ai, api, web, sim, repo
- `develop`(최종 병합), `release`(운영)에 직접 push 금지. feat/* → develop은 MR + 리뷰 + squash merge. `main`은 쓰지 않는다.

## 프로젝트 약속

- 단위는 SI (m, m/s, rad). 파트 간 인터페이스는 `docs/spec/`의 명세가 기준이다.
  명세와 코드가 다르면 임의로 맞추지 말고 사람에게 확인한다.
- NUCLEO 보드는 3.3V 로직, RAM 20KB — 펌웨어에서 동적 할당·큰 버퍼를 피한다.
- 새 라이브러리 추가는 사람의 확인을 받는다.

## 하지 않는 일 (사람만 한다)

- 모터 제어, 비상정지, watchdog, 통신 단절 시 정지 로직을 AI 단독으로 작성·수정하지 않는다.
- 펌웨어 플래싱, 실기(로봇) 재시작/실행을 하지 않는다.
- `develop`/`release` push, `--no-verify`, force push를 하지 않는다.
- 비밀 정보(`.env`, 키 파일, API 토큰)를 읽어 출력하거나 커밋하지 않는다.
