# bot

- 수정 요청 봇. 기준 문서는 `Docs/spec/fix-request-bot.md` — 명세와 코드가 다르면 명세를 고치는 MR을 먼저 올린다.
- 의존성은 uv 로 관리한다: `uv sync` (설치), `uv run pytest` (테스트), `uv run uvicorn app.main:app --reload` (로컬 실행).
  라이브러리 추가는 사람의 확인을 받고 `uv add` 로 넣는다 (`uv.lock` 함께 커밋).
- 라우트에는 `/bot` 을 붙이지 않는다. Caddy 가 `/bot/*` 를 떼고 넘긴다.
- Mattermost 명령에는 몇 초 안에 답한다. 오래 걸리는 일(LLM, Jira)은 큐에 넣어 워커가 한다.
- LLM에는 요청 원문과 이슈·MR의 제목·상태·요약만 보낸다. 코드, diff, 비밀 값은 보내지 않는다.
