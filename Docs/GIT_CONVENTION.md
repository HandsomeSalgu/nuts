# Git 컨벤션 가이드

브랜치 전략 · 커밋 메시지 · Merge Request(MR) 규칙과, 이를 자동으로 검사하는
로컬 Git 훅 / GitLab CI 사용법을 정리한 문서다.

> 규칙의 실제 정의(정규식)는 [`.githooks/commit-convention.sh`](../.githooks/commit-convention.sh)
> 하나에 있다. 이 문서와 내용이 다르면 그 파일이 기준이다.

## 먼저 읽기: 자동으로 되는 것 / 직접 해야 하는 것

**자동으로 해주는 것** (훅 설정 후)

- 커밋 제목 앞의 `[PROJ-번호]` 자동 입력 (브랜치명에서 가져온다)
- 커밋 제목 형식 검사 — 틀리면 커밋이 거부되고 올바른 예시가 출력된다
- 브랜치명 형식 검사
- 메시지 없이 `git commit` 하면 타입 · 범위를 번호로 고르는 대화형 입력
- MR 제목 · 브랜치명 CI 검사 (훅을 우회해도 서버에서 다시 걸러진다)

**직접 해야 하는 것**

1. **훅 활성화 (clone 후 1회):** `git config core.hooksPath .githooks`
   — 안 하면 로컬 자동 입력 · 검사가 모두 꺼진다. ([2. 최초 설정](#2-최초-설정-팀원별-1회))
   **gitleaks도 설치한다** (비밀키 검사. 안 하면 이 검사만 조용히 건너뛰어진다).
2. **브랜치를 규칙대로 만들기:** `타입/PROJ-번호-영문-요약`
   — 지라키를 브랜치명에서 가져오므로, 키가 없는 브랜치에서는 자동 입력이 안 된다.
3. **타입 · 범위 · 설명 쓰기:** `feat(base): 무엇을 했는지` — 어떤 변경이고 어느 파트인지는 사람이 정한다.
4. **MR 열기 · 리뷰 받기 · squash merge:** MR 제목이 develop 의 커밋 제목이 된다. 커밋이 규칙대로면 GitLab 이 채워주는 제목 그대로 통과하는 경우가 많다.
5. **`develop`, `release` 에 직접 push 하지 않기.**

**검사하지 못하는 것:** 지라키가 Jira 에 실제로 있는 이슈인지, 브랜치 이름과 실제 작업 내용이 맞는지는 확인하지 않는다. 오타 주의.

## 목차

1. [한눈에 보기](#1-한눈에-보기)
2. [최초 설정 (팀원별 1회)](#2-최초-설정-팀원별-1회)
3. [브랜치 전략](#3-브랜치-전략)
4. [커밋 메시지](#4-커밋-메시지)
5. [Merge Request와 병합 규칙](#5-merge-request와-병합-규칙)
6. [문제 해결 (FAQ)](#6-문제-해결-faq)
7. [규칙 변경 방법](#7-규칙-변경-방법)
8. [미정 사항](#8-미정-사항)

---

## 1. 한눈에 보기

| 항목        | 규칙                                                  | 자동 검사                            |
| ----------- | ----------------------------------------------------- | ------------------------------------ |
| 커밋 메시지 | `[PROJ-번호] 타입(범위): 무엇을 했는지`         | 로컬 `commit-msg` 훅                 |
| 브랜치명    | `타입/PROJ-번호-영문-요약`                      | 로컬 `commit-msg` 훅 · CI `branch-lint` |
| MR 제목     | 커밋 메시지와 같은 형식 (squash 후 develop 커밋 제목이 됨) | CI `mr-title-lint`               |
| 병합        | MR + 리뷰 1명 이상 + squash merge                     | GitLab 설정 · 리뷰어 확인            |
| 보호        | `develop`, `release` 직접 push 금지                   | GitLab 보호 브랜치 설정              |

- 로컬 훅은 `git commit` 시점에 바로 막고, CI는 MR 단계에서 제목과 브랜치명을 한 번 더 검사한다.
- 브랜치명에 Jira 키가 있으면 커밋 메시지 앞의 `[PROJ-번호]`는 자동으로 붙는다.

### README 정리 작업의 번호 없는 예외

승인된 `docs/readme-update` 브랜치에서는 `docs(repo): README 설명` 형식의 커밋·MR 제목을 허용한다.
변경 경로는 `Docs/README.md`, `Docs/images/` 바로 아래 이미지 파일, `.gitattributes`와
이 예외를 정의하는 `.githooks/commit-convention.sh`, `.githooks/commit-msg`, `.gitlab-ci.yml`,
`Docs/GIT_CONVENTION.md`로 제한한다. 로컬 커밋은 staged 변경, CI는 MR 전체 변경을 검사한다.
다른 브랜치·제목·코드 변경에는 기존 Jira 번호 규칙을 그대로 적용하며, 검사 훅은 유지한다.

## 2. 최초 설정 (팀원별 1회)

레포를 clone 한 뒤 아래 명령을 한 번 실행한다.

```bash
git config core.hooksPath .githooks
```

- 확인: `git config --get core.hooksPath` → `.githooks` 가 출력되면 된다.

커밋 직전 검사(`pre-commit` 훅)와 `make check` 는 아래 도구를 쓴다.

| 도구        | 용도                                   | 설치                                           | 필수 여부                         |
| ----------- | -------------------------------------- | ---------------------------------------------- | --------------------------------- |
| `gitleaks`  | API 키 · 토큰 · 비밀번호가 코드에 들어갔는지 검사 | Windows: `winget install --id Gitleaks.Gitleaks -e` / macOS: `brew install gitleaks` | **전원 설치** (없으면 경고만 하고 건너뜀) |
| `ruff`      | Python lint · 포맷 (Python 파일이 있을 때) | `pip install ruff`                             | Python 작업자                     |
| `pytest`    | Python 테스트 (테스트 파일이 있을 때)  | `pip install pytest`                           | Python 작업자                     |
| Docker · JDK 21 | 백엔드 테스트 (`backend/` 가 바뀌었을 때, 몇 분) | Docker Desktop, JDK 21                     | 백엔드 작업자 (Docker 가 꺼져 있으면 건너뜀) |

- Windows 에서 gitleaks 설치 후에는 **새 터미널을 열어야** PATH 에 잡힌다. `gitleaks version` 이 출력되면 된다.
- 한 번 push 된 키는 이력에서 지워도 노출된 것으로 봐야 하며, 키를 폐기하고 새로 발급해야 한다.
  gitleaks 는 이런 사고를 커밋 전에 막기 위한 장치다.
- `make` 가 없는 환경(Windows)에서는 `sh scripts/check.sh` 로 같은 검사를 실행한다.
- 설정하지 않아도 MR의 CI에서 제목·브랜치명은 걸러지지만, 그때는 이미 push 한 뒤라
  고치기 번거로우므로 로컬 설정을 권장한다.
- 터미널이든 VSCode 소스 제어 패널이든 내부적으로 `git commit`을 호출하므로
  어떤 환경에서 커밋해도 훅은 동일하게 동작한다.

**CAD 파일을 다루는 사람만** Git LFS 를 설정한다. `Docs/hardware_docs/CAD/` 의 모델 파일은 LFS 로 관리된다.

```bash
# 설치: Windows 는 Git for Windows 에 포함 / macOS: brew install git-lfs
git lfs install --skip-repo
```

- `--skip-repo` 를 꼭 붙인다. 빼면 `.githooks/` 에 기본 LFS 훅을 만들려고 한다. push 할 때 LFS 업로드는 `.githooks/pre-push` 가 맡는다.
- 설정하지 않은 사람은 CAD 파일이 내용 대신 짧은 포인터 텍스트로 받아진다. CAD 를 다루지 않으면 그대로 두면 된다.

## 3. 브랜치 전략

```
release  ← 운영·시연용 (develop에서 검증된 것만 병합, 버전은 태그 v0.1.0 등으로 남김)
develop  ← 최종 병합 브랜치 (통합·테스트)
feat/PROJ-123-odom-publisher     (develop에서 분기 → develop으로 병합)
fix/PROJ-130-uart-timeout        (develop에서 분기 → develop으로 병합)
hotfix/PROJ-140-estop            (release에서 분기 → release·develop 둘 다 병합)
```

`main` 은 쓰지 않는다. Jenkins 는 `develop` 병합 때 검사·빌드·테스트를 하고, `release` 병합 때 운영 환경에 자동 배포한다 ([`infra/README.md`](../infra/README.md)).

### 3.1 형식

```
타입/PROJ-{이슈번호}-{영문-요약}
```

| 타입       | 용도                                                          | 분기 → 병합        |
| ---------- | ------------------------------------------------------------- | ------------------ |
| `feat`     | 새 기능 추가                                                  | develop → develop  |
| `fix`      | develop에서 발견한 버그 수정                                  | develop → develop  |
| `hotfix`   | release(운영)에서 발견한 버그 긴급 수정                       | release → release **와 develop 둘 다** |
| `refactor` | 동작은 그대로 두고 코드 구조만 개선 (함수 분리, 변수명 정리, 중복 제거) | develop → develop |
| `docs`     | 문서만 변경 (README, 프로토콜 명세, 주석 수정)                | develop → develop  |
| `chore`    | 기능과 무관한 설정·관리 (.gitignore, 의존성 버전, CI 설정, 빌드 스크립트) | develop → develop |

### 3.2 규칙

- `{이슈번호}`는 Jira 이슈 번호다. 브랜치 하나는 Jira 이슈 하나에 대응한다.
- `{영문-요약}`에는 **영문 · 숫자 · 하이픈(`-`)만** 쓴다. 한글, 공백, 밑줄(`_`), 마침표는 안 된다.
- 접두어는 위 6개 타입만 허용된다. `feature/`, `bugfix/`, `release/` 등은 거부된다.
  (운영 브랜치는 접두어 없는 `release` 하나다.)
- `develop`, `release`는 이름 검사를 생략한다. 두 브랜치에는 **직접 push 하지 않는다.**

### 3.3 브랜치 만들기

```bash
git switch develop
git pull
git switch -c feat/PROJ-123-odom-publisher

# hotfix 만 release 에서 분기한다
git switch release
git pull
git switch -c hotfix/PROJ-140-estop
```

## 4. 커밋 메시지

### 4.1 형식

```
[PROJ-이슈번호] 타입(범위): 무엇을 했는지

(선택) - 무엇을 왜 바꿨는지 목록으로 2~3줄
```

예:

```
[PROJ-123] feat(base): 엔코더 기반 오도메트리 발행

- /odom, odom-> base_link TF 50Hz 발행
- 바퀴 지름, 축간 거리 파라미터화
```

- **제목(첫 줄)만 검사한다.** 본문은 자유지만 위처럼 `-` 목록으로 2~3줄 쓰는 것을 권장하고,
  사소한 변경이면 생략해도 된다. 제목과 본문 사이에는 한 줄을 비운다.
- 공백은 정확히 한 칸씩: `[키]␣타입`, `):␣설명`
- 이슈 키는 제목 **맨 앞**, 대괄호 안에 둔다.
- **범위는 필수**다.

### 4.2 타입

[3.1 브랜치 타입](#31-형식)과 동일하다: `feat`, `fix`, `hotfix`, `refactor`, `docs`, `chore`.

### 4.3 범위 (파트명)

| 범위     | 파트        |
| -------- | ----------- |
| `base`   | 베이스(구동) |
| `arm`    | 로봇 팔     |
| `nav`    | 내비게이션  |
| `sensor` | 센서        |
| `ai`     | AI          |
| `api`    | 백엔드 API  |
| `web`    | 웹          |
| `sim`    | 시뮬레이션  |
| `repo`   | 저장소 공통 (훅 · CI · 문서 · 설정 등 특정 파트에 속하지 않는 작업) |

여러 파트에 걸치면 가장 비중이 큰 파트 하나를 고른다.

### 4.4 예시

| 결과 | 제목                                                        | 이유                       |
| ---- | ----------------------------------------------------------- | -------------------------- |
| 통과 | `[PROJ-123] feat(base): 엔코더 기반 오도메트리 발행`  |                            |
| 통과 | `[PROJ-42] fix(api): 토큰 만료 시 무한 리다이렉트 수정` |                          |
| 거부 | `feat(base): 엔코더 기반 오도메트리 발행`                   | 이슈 키 없음 (키 있는 브랜치면 자동으로 붙어 통과) |
| 거부 | `PROJ-123 feat(base): 오도메트리 발행`                | 이슈 키에 대괄호 없음      |
| 거부 | `[PROJ-123] feat: 오도메트리 발행`                    | 범위 없음                  |
| 거부 | `[PROJ-123] feat(Base): 오도메트리 발행`              | 범위 대문자                |
| 거부 | `[PROJ-123] feat(lidar): 오도메트리 발행`             | 허용되지 않은 범위         |
| 거부 | `[PROJ-123] feature(base): 오도메트리 발행`           | 허용되지 않은 타입         |
| 거부 | `[PROJ-123] feat(base):오도메트리 발행`               | `:` 뒤 공백 없음           |
| 거부 | `✨ feat(base): 오도메트리 발행 (PROJ-123)`           | 이전 형식 (이모지·키 위치) |

### 4.5 이슈 키 자동 입력과 대화형 입력

`prepare-commit-msg` 훅이 브랜치명에서 Jira 키를 꺼내 제목 앞에 붙여준다.

```bash
# 브랜치: feat/PROJ-123-odom-publisher
git commit -m "feat(base): 엔코더 기반 오도메트리 발행"
# → [PROJ-123] feat(base): 엔코더 기반 오도메트리 발행
```

- 제목에 이미 `[키]`가 있으면 손대지 않는다.
- VSCode 소스 제어 입력창으로 커밋해도 키 자동 입력은 동작한다.
- `develop`, `release` 처럼 브랜치명에 키가 없으면 자동 입력되지 않으므로 직접 써야 한다.

터미널에서 메시지 없이 `git commit`만 실행하면 타입·범위·설명을 물어보고 제목을 완성해준다.

```
$ git commit
커밋 타입을 선택하세요 (issue=PROJ-123):
  1) feat      2) fix       3) hotfix
  4) refactor  5) docs      6) chore
번호 입력 (그냥 엔터=건너뛰고 직접 작성): 1
범위(파트)를 선택하세요:
  1) base  2) arm  3) nav  4) sensor
  5) ai    6) api  7) web  8) sim
  9) repo (저장소 공통: 훅/CI/문서 등)
번호 입력 (그냥 엔터=건너뛰고 직접 작성): 1
설명 입력: 엔코더 기반 오도메트리 발행
# → 에디터에 "[PROJ-123] feat(base): 엔코더 기반 오도메트리 발행" 이 채워진 채로 열린다
```

엔터만 누르면 평소처럼 빈 에디터가 열린다.

### 4.6 검사 예외

| 대상                      | 로컬 훅 | 비고                                                       |
| ------------------------- | ------- | ---------------------------------------------------------- |
| merge 커밋                | 제외    | Git이 자동 생성한 메시지                                   |
| `fixup!` / `squash!` 커밋 | 제외    | 임시 커밋. squash merge 되므로 최종 MR 제목만 맞으면 된다  |
| `git commit --no-verify`  | 우회됨  | 로컬만 건너뛴다. MR 제목은 CI에서 다시 검사된다            |

## 5. Merge Request와 병합 규칙

### 5.1 병합 규칙

- **feat/fix/refactor/docs/chore → develop**: MR을 열고 **1명 이상 리뷰**를 받은 뒤 **squash merge** 한다.
  squash merge 를 해야 MR 제목이 develop 의 커밋 제목이 되어 이력이 깔끔하게 유지된다.
- **develop → release**: develop 에서 검증된 것만 MR로 병합하고, 병합한 커밋에 버전 태그(`v0.1.0` 등)를 단다 (운영/시연용).
- **hotfix → release, develop**: release 에서 분기해 release 에 병합하고, 같은 수정을 develop 에도 병합한다.
- **`develop`, `release` 에는 직접 push 하지 않는다.**

> 위 규칙 중 GitLab 설정으로 강제해야 하는 부분(저장소 관리자가 1회 설정):
> - Settings → Repository → Protected branches: `develop`, `release` 의 Allowed to push 를 **No one** 으로
> - Settings → Repository → Default branch: `develop`
> - Settings → Merge requests → Squash commits: **Require** (또는 Encourage)
> - Settings → Merge requests → Merge request approvals: 승인 **1명 이상**

### 5.2 MR 제목

커밋 메시지 제목과 같은 형식이다. squash 후 이 제목이 그대로 develop 의 커밋 제목이 된다.
GitLab 이 붙이는 `Draft:` 접두어는 검사에서 무시된다.

```
[PROJ-123] feat(base): 엔코더 기반 오도메트리 발행
```

개별 커밋은 squash 로 사라지므로 CI 는 개별 커밋이 아니라 **MR 제목만** 검사한다.
(개별 커밋 형식은 로컬 훅이 지키며, 지키지 못한 커밋이 있어도 병합에는 영향이 없다.)

### 5.3 올리기 전 체크

- [ ] 브랜치명과 MR 제목이 [규칙](#3-브랜치-전략)을 따른다.
- [ ] `.env`, 키 파일(`*.pem`, `*.key`) 등 비밀 정보가 포함되지 않았다 (`.gitignore` 로 기본 차단).

### 5.4 템플릿 작성

MR 생성 화면에서 `Default` 템플릿이 채워진다. 채워지지 않으면 Description 위의
템플릿 선택 드롭다운에서 `Default` 를 고른다.

| 항목                    | 작성 내용                                                                          |
| ----------------------- | ---------------------------------------------------------------------------------- |
| 파트                    | 영향받는 파트(base, arm, nav, sensor, ai, api, web, sim, repo)에 `x` 표시           |
| 관련 이슈               | `Closes PROJ-{번호}`                                                         |
| 작업 내용 & 테스트 방법 | 무엇을 왜 바꿨는지 `-` 목록 2~3줄(사소하면 한 줄), 리뷰어가 확인할 실행 · 테스트 방법 |
| AI 사용                 | 맡긴 일 / 고친 점 / 배운 점 3줄. AI를 안 썼으면 "없음"                              |
| 체크리스트              | `make check` 통과, 설명 가능한 코드, 안전 코드를 건드렸다면 리뷰어 2인               |
| 리뷰어에게 (선택)       | 특별히 봐줬으면 하는 부분, 고민되는 지점                                           |

> `Closes PROJ-{번호}` 같은 closing 키워드는 GitLab–Jira 연동이 설정돼 있을 때
> 기본 브랜치에 머지되면서 Jira 이슈를 자동으로 종료하는 데 쓰인다.

### 5.5 CI 검사

파이프라인은 **MR 이벤트에서만** 생성된다 (브랜치 push 만으로는 돌지 않는다).

| job             | 검사 내용     | 범위                                |
| --------------- | ------------- | ----------------------------------- |
| `mr-title-lint` | MR 제목       | `Draft:` 접두어 제외                |
| `branch-lint`   | 소스 브랜치명 | `develop`, `release` 는 생략        |

### 5.6 CI가 실패했을 때

**MR 제목 위반** — GitLab MR 화면에서 제목을 고치면 파이프라인이 다시 돈다. 코드 수정은 필요 없다.

**브랜치명 위반** — GitLab MR은 소스 브랜치를 바꿀 수 없으므로 올바른 이름으로 다시 push 하고 MR을 새로 연다.

```bash
git branch -m feat/PROJ-123-odom-publisher
git push -u origin feat/PROJ-123-odom-publisher
# 기존 MR은 닫고, 잘못된 원격 브랜치는 삭제한다
git push origin --delete <잘못된-브랜치명>
```

## 6. 문제 해결 (FAQ)

#### 훅이 동작하지 않는다

- `git config --get core.hooksPath` 가 `.githooks` 인지 확인한다 ([2. 최초 설정](#2-최초-설정-팀원별-1회)).
- macOS / Linux 에서 커밋할 때 `hint: The '.githooks/pre-commit' hook was ignored because it's not set as executable.`
  가 보이면 실행 권한이 빠진 것이다: `chmod +x .githooks/commit-msg .githooks/prepare-commit-msg .githooks/pre-commit .githooks/pre-push`

#### `/bin/sh^M: bad interpreter` 오류가 난다

훅 파일이 CRLF 로 체크아웃된 경우다. `.gitattributes` 가 `.githooks/**` 와 `*.sh` 를 LF 로
고정하므로, 해당 파일을 지우고 다시 체크아웃하면 된다.

```bash
rm .githooks/commit-msg .githooks/prepare-commit-msg .githooks/commit-convention.sh
git checkout -- .githooks
```

#### 정적 브랜치(`develop`, `release`)에서 커밋이 거부된다

브랜치명 검사는 생략되지만 커밋 메시지 검사는 그대로 적용된다. 키 자동 입력이 안 되므로
`[PROJ-번호]` 를 직접 붙인다. 애초에 정적 브랜치에는 직접 커밋하지 않는다.

#### 허용된 타입 · 범위가 아닌 것이 필요하다

팀에서 합의해 [7. 규칙 변경 방법](#7-규칙-변경-방법)대로 추가한다. 임의로 우회하지 않는다.

## 7. 규칙 변경 방법

1. [`.githooks/commit-convention.sh`](../.githooks/commit-convention.sh) 의 `TYPES` · `SCOPES` · 정규식을 수정한다.
   로컬 `commit-msg` 훅과 CI(`.gitlab-ci.yml`)가 이 파일을 함께 source 하므로 둘 다 자동으로 반영된다.
2. type · 범위를 추가 · 변경했다면 [`.githooks/prepare-commit-msg`](../.githooks/prepare-commit-msg) 의
   **대화형 선택 메뉴도 같이** 고친다 (메뉴는 별도로 작성돼 있다).
3. MR 템플릿의 파트 체크 항목과 이 문서의 해당 표와 예시를 갱신한다.
4. 규칙 변경 자체도 이 컨벤션을 따르는 MR로 올린다.

## 8. 미정 사항

아래는 아직 결정되지 않아 이 문서와 설정에 반영하지 않았다. 결정되는 대로 추가한다.

- develop → release 병합 시점(릴리스 주기)과 버전 번호 규칙
- 기술 스택별 `.gitignore` 항목
