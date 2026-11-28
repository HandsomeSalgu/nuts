# Git Hooks

커밋 메시지 / 브랜치명이 팀 컨벤션(Jira 키 포함)을 따르는지 커밋 시점에
바로 검사하고, 브랜치명의 Jira 키를 커밋 메시지에 자동으로 채워준다.
자세한 규칙은 [`Docs/GIT_CONVENTION.md`](../Docs/GIT_CONVENTION.md) 참고.

## 활성화 (팀원별 최초 1회)

```
git config core.hooksPath .githooks
```

이후 로컬에서 컨벤션에 맞지 않는 커밋은 `git commit` 시점에 즉시 거부된다.
GitLab CI(`.gitlab-ci.yml`)는 같은 규칙으로 MR 제목과 브랜치명을 검사한다.
(squash merge 하므로 MR 제목이 develop의 커밋 제목이 된다.)
터미널이든 VSCode의 소스 제어 패널이든 내부적으로 `git commit`을 호출하므로
hook은 어떤 환경에서 커밋하든 동일하게 동작한다.

## 파일 구성

- `commit-convention.sh` — 정규식(타입, 범위, 제목, 브랜치 패턴)을 정의하는 단일 소스.
  `.gitlab-ci.yml`의 lint job도 이 파일을 그대로 source해서 쓰므로, 규칙을 바꿀 때
  이 파일 하나만 고치면 로컬 hook과 CI가 항상 같은 규칙을 검사한다.
  (타입/범위를 바꿀 때는 `prepare-commit-msg`의 대화형 메뉴도 같이 고친다.)
- `commit-msg` — 커밋 메시지/브랜치명이 컨벤션을 지키는지 검사, 어기면 커밋을 막는다.
  merge 커밋은 검사에서 제외된다.
- `prepare-commit-msg` — 현재 브랜치명에서 Jira 키(`PROJ-123`)를 추출해
  커밋 메시지 제목 앞에 `[PROJ-123] `를 자동으로 붙여준다. 이미 `[키]`가
  있으면 손대지 않는다. 메시지 없이 `git commit`을 실행하면(터미널)
  타입/범위/설명을 대화형으로 물어 형식을 자동 완성해준다.
