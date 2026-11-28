# backend

- 테스트: `./gradlew test`. Testcontainers로 PostgreSQL·EMQX를 띄우므로 Docker가 켜져 있어야 한다. `backend/`를 바꿨으면 `make check`가 이 테스트까지 돌린다(몇 분, Bash 시간 제한을 넉넉히). Docker가 꺼져 있으면 건너뛰므로 "건너뜀" 출력이면 통과로 보지 않는다.
- 로컬 실행: `docker compose up -d`(PostgreSQL + EMQX) 후 `./gradlew bootRun`. 확인은 `GET /health`.
- 스키마는 Flyway 새 버전 파일(`V{번호}__{설명}.sql`)로만 바꾼다. 적용된 마이그레이션은 고치지 않는다. `ddl-auto` 는 `validate` 를 유지한다.
- 로봇–서버 메시지 형식은 #93에서 정하는 규격(docs/spec/)을 따른다. 규격에 없는 필드를 임의로 만들지 않는다.
- 작업 상태 전이, 중단·재개·실패 처리 코드는 위험도 높음: 사람 리뷰 2인.
- 시각은 KST, 단위는 SI.
