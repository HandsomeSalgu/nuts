#!/bin/bash
# EC2 서버 작업 스크립트. Jenkins가 배포 전용 SSH 키로 접속하면 authorized_keys 의
# command= 설정으로 이 스크립트만 실행된다 (임의 명령 불가). 사용법은 infra/README.md.
#   ssh ubuntu@host.docker.internal "dev <커밋 해시>"    dev 환경 배포 (develop 브랜치). 운영은 "prod" (release 브랜치)
#   ssh ubuntu@host.docker.internal "test <커밋 해시>"   백엔드 테스트 (Testcontainers 라 호스트 Docker 사용)
#   ssh ubuntu@host.docker.internal "backup"             PostgreSQL 백업 (서버 안 7일 보관)
#
# 배포 순서: 체크아웃 → 백엔드·봇 이미지 빌드(커밋 태그) → 컨테이너 교체 → /health 확인 → 실패 시 이전 태그로 롤백
# DB 마이그레이션은 백엔드가 시작할 때 Flyway가 적용한다.
#
# 커밋은 저장소 옆의 작업 폴더(a201-build/<용도>, git worktree)에 체크아웃한다.
# 서버의 저장소 자체는 develop 브랜치에 그대로 두어 공용 설정을 git pull 로만 갱신한다.
# 실행 중에 이 파일이 바뀌어도 영향이 없도록 전체를 main 함수로 감싸 먼저 다 읽은 뒤 실행한다.

main() {
  set -euo pipefail
  # $(checkout ...) 안에서 실패해도 멈추도록 한다
  shopt -s inherit_errexit

  # forced command 로 실행되면 인자가 SSH_ORIGINAL_COMMAND 로 들어온다
  # shellcheck disable=SC2086
  set -- ${SSH_ORIGINAL_COMMAND:-$*}
  local mode="${1:-}" sha="${2:-}"

  local infra repo base
  infra="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  repo="$(dirname "$infra")"
  base="$(dirname "$repo")"

  case "$mode" in
    dev|prod) need_sha "$sha"; deploy "$mode" "$sha" ;;
    test) need_sha "$sha"; run_tests "$sha" ;;
    backup) backup ;;
    *) echo "사용법: dev|prod|test <커밋 해시>, backup  (받은 값: '$mode')" >&2; exit 2 ;;
  esac
}

need_sha() {
  if ! [[ "$1" =~ ^[0-9a-f]{7,40}$ ]]; then
    echo "커밋 해시가 올바르지 않음: '$1'" >&2; exit 2
  fi
}

# $1: 작업 폴더 이름, $2: 커밋. 체크아웃한 폴더 경로를 출력한다
checkout() {
  local dir="$base/a201-build/$1"
  # Git LFS 파일(CAD 등)은 빌드에 필요 없으므로 받지 않는다
  export GIT_LFS_SKIP_SMUDGE=1
  git -C "$repo" fetch --quiet origin
  if [ -d "$dir" ]; then
    git -C "$dir" checkout --quiet --detach "$2"
  else
    git -C "$repo" worktree add --quiet --detach "$dir" "$2"
  fi
  echo "$dir"
}

deploy() {
  local env="$1" sha="$2"
  local env_file="$infra/app/.env.$env"
  local state_file="$infra/app/.deployed-$env"
  local project="a201-$env"

  [ -f "$env_file" ] || { echo "$env_file 없음 (.env.example 참고)" >&2; exit 2; }

  # 같은 환경에 두 배포가 겹치지 않게 잠근다
  exec 9>"/tmp/a201-deploy-$env.lock"
  flock -w 600 9 || { echo "다른 배포가 끝나지 않음" >&2; exit 3; }

  # TODO: 로봇 작업 상태 API가 생기면, 작업 중일 때 배포를 미루고 종료한다.

  echo "== [$env] 소스 체크아웃 $sha"
  local build_dir
  build_dir="$(checkout "$env" "$sha")"

  echo "== [$env] 백엔드·봇 이미지 빌드"
  docker build --quiet -t "a201-backend:$sha" "$build_dir/backend"
  docker build --quiet -t "a201-bot:$sha" "$build_dir/bot"

  local prev=""
  [ -f "$state_file" ] && prev="$(cat "$state_file")"

  # 앱 구성은 배포하는 커밋의 것을 쓰고, 비밀 값(.env)과 배포 기록은 저장소 쪽에 둔다
  up() { # $1: 띄울 태그
    BACKEND_TAG="$1" docker compose -p "$project" --env-file "$env_file" \
      -f "$build_dir/infra/app/compose.yml" up -d --remove-orphans
  }

  healthy() { # $1: 환경 파일의 포트 키 (BACKEND_HOST_PORT, BOT_HOST_PORT)
    local port
    port="$(grep -E "^$1=" "$env_file" | cut -d= -f2)"
    for _ in $(seq 1 30); do
      curl -fsS "http://127.0.0.1:$port/health" >/dev/null 2>&1 && return 0
      sleep 3
    done
    echo "== [$env] $1($port) /health 응답 없음" >&2
    return 1
  }

  echo "== [$env] 컨테이너 교체 (이전: ${prev:-없음})"
  up "$sha"

  if healthy BACKEND_HOST_PORT && healthy BOT_HOST_PORT; then
    echo "$sha" >"$state_file"
    echo "== [$env] 배포 성공 $sha"
  else
    echo "== [$env] /health 실패" >&2
    if [ -n "$prev" ]; then
      # 봇이 생기기 전 커밋으로 돌아가면 그 태그의 봇 이미지가 없다. 이때는 지금 봇 이미지로 대신한다
      docker image inspect "a201-bot:$prev" >/dev/null 2>&1 ||
        docker tag "a201-bot:$sha" "a201-bot:$prev"
      echo "== [$env] 이전 태그로 롤백 $prev" >&2
      up "$prev"
    fi
    exit 1
  fi

  deploy_web "$env" "$build_dir"
  # 서버 저장소는 develop 이므로 dev 배포 때만 공용 설정(Caddy)을 갱신한다
  [ "$env" = dev ] && refresh_caddy

  # 이미지가 쌓여 디스크가 차지 않게 최근 5개만 남긴다 (사용 중인 이미지는 지워지지 않는다)
  for image in a201-backend a201-bot; do
    docker images "$image" --format '{{.Tag}}' | tail -n +6 |
      while read -r tag; do docker rmi "$image:$tag" >/dev/null 2>&1 || true; done
  done
}

# 관제 화면을 Node 컨테이너에서 빌드해 Caddy 가 내보내는 폴더(a201-web/<환경>)에 둔다.
# dev 는 /dev/ 아래에서 서비스하므로 --base=/dev/ 로 빌드한다 (frontend/README.md).
# 실패해도 백엔드 배포는 이미 끝났으므로 배포 전체를 실패로 만들지 않고 이전 화면을 그대로 둔다.
# 서버에 올리는 화면은 실제 백엔드를 쓴다 (VITE_DATA_SOURCE=api). 빼면 화면 안의 예시 데이터(mock)가 나온다
deploy_web() {
  local env="$1" build_dir="$2"
  local out="$base/a201-web/$env" tmp="$base/a201-web/.build-$env"
  local args=""
  [ "$env" = dev ] && args="--base=/dev/"

  echo "== [$env] 관제 화면 빌드"
  if rm -rf "$tmp" && mkdir -p "$tmp" "$out" && docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp \
      -e VITE_DATA_SOURCE=api \
      -v "$build_dir/frontend:/src:ro" -v "$tmp:/out" -w /tmp \
      node:22-alpine sh -c "cp -r /src /tmp/app && cd /tmp/app && npm ci --no-audit --no-fund && npm run build -- $args --outDir /out --emptyOutDir"; then
    # 폴더째 바꾸지 않고 내용만 교체한다 (Caddy 가 마운트한 폴더를 유지)
    find "$out" -mindepth 1 -delete && cp -r "$tmp"/. "$out"/ && echo "== [$env] 관제 화면 배포 완료" || echo "== [$env] 화면 파일 교체 실패" >&2
  else
    echo "== [$env] 관제 화면 빌드 실패 (이전 화면 유지)" >&2
  fi
  rm -rf "$tmp" || true
}

# 서버 저장소(develop)를 갱신하고 Caddy 설정을 반영한다. Jenkins 는 자기 자신을 끊게 되므로 건드리지 않는다.
# compose 변경(마운트 등)이 있으면 Caddy 만 다시 만들고, Caddyfile 만 바뀌었으면 무중단 reload 한다.
# 실패해도 앱 배포는 유지한다.
refresh_caddy() {
  echo "== [caddy] 공용 설정 갱신"
  export GIT_LFS_SKIP_SMUDGE=1
  if git -C "$repo" pull --quiet --ff-only &&
     (cd "$infra" && docker compose up -d caddy &&
      docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile); then
    echo "== [caddy] 반영 완료"
  else
    echo "== [caddy] 반영 실패 (수동 확인 필요)" >&2
  fi
}

# 백엔드 테스트를 호스트 Docker 위의 JDK 컨테이너에서 돌린다.
# 테스트가 띄우는 PostgreSQL(Testcontainers)도 호스트 Docker에 뜬다.
run_tests() {
  local sha="$1"
  exec 9>"/tmp/a201-test.lock"
  flock -w 1200 9 || { echo "다른 테스트가 끝나지 않음" >&2; exit 3; }

  echo "== [test] 소스 체크아웃 $sha"
  local dir
  dir="$(checkout test "$sha")"

  # Gradle 캐시를 빌드 사이에 재사용한다. 파일 소유자가 ubuntu 가 되도록 같은 uid 로 실행한다
  local cache="$base/a201-build/.gradle"
  mkdir -p "$cache"

  echo "== [test] ./gradlew test"
  # 호스트 네트워크로 띄워 Testcontainers 가 띄운 컨테이너(PostgreSQL, Ryuk)에 localhost 로 붙는다.
  # 브리지 네트워크에서 호스트 IP로 붙으면 서버 방화벽(ufw)에 막혀 Ryuk 연결이 실패한다.
  docker run --rm \
    --network host \
    --user "$(id -u):$(id -g)" \
    --group-add "$(stat -c %g /var/run/docker.sock)" \
    -e HOME=/tmp -e GRADLE_USER_HOME=/gradle \
    -e TESTCONTAINERS_HOST_OVERRIDE=localhost \
    -v /var/run/docker.sock:/var/run/docker.sock \
    -v "$cache:/gradle" \
    -v "$dir/backend:/workspace" -w /workspace \
    eclipse-temurin:21-jdk \
    sh gradlew test --no-daemon
}

# 실행 중인 환경의 DB를 pg_dump 로 떠서 서버 안에 7일치 보관한다.
# TODO: EC2 밖 저장소(S3 등)가 정해지면 업로드를 붙인다. 지금은 EC2가 사라지면 백업도 사라진다.
backup() {
  local dir="$base/a201-backup"
  mkdir -p "$dir"
  umask 077

  local done_any=""
  for env in prod dev; do
    local container="a201-$env-postgres-1"
    docker ps --format '{{.Names}}' | grep -qx "$container" || continue

    local file
    file="$dir/$env-$(date +%Y%m%d-%H%M%S).dump"
    echo "== [backup] $env → $file"
    docker exec "$container" sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' >"$file.tmp"
    mv "$file.tmp" "$file"
    find "$dir" -name "$env-*.dump" -mtime +7 -delete
    done_any=1
  done

  [ -n "$done_any" ] || { echo "실행 중인 DB가 없음" >&2; exit 1; }
  echo "== [backup] 완료"
  ls -lh "$dir"
}

main "$@"; exit
