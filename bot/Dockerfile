# 수정 요청 봇 이미지. infra/deploy/deploy.sh 가 커밋 해시로 태그를 붙여 빌드한다.
# 같은 이미지로 API(uvicorn)와 워커(python -m app.worker)를 띄운다 (infra/app/compose.yml).
FROM python:3.13-slim

# 로봇·서버 로그 시각을 KST로 맞춘다 (PROJ-29)
# HF_HOME: bot 사용자는 홈 폴더가 없다. Hugging Face 다운로드 도구가 홈(~/.cache)에 쓰려다
# Permission denied 로 모델을 못 받으므로, 캐시도 쓰기 가능한 모델 볼륨(/models) 안에 둔다
ENV TZ=Asia/Seoul \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    FASTEMBED_CACHE_PATH=/models \
    HF_HOME=/models/huggingface \
    PATH=/app/.venv/bin:$PATH

WORKDIR /app
# uv 버전은 Jenkins 이미지(infra/jenkins/Dockerfile)와 맞춘다
RUN pip install --no-cache-dir uv==0.12.5

# 의존성 레이어를 소스와 분리해 소스만 바뀌었을 때 다시 받지 않게 한다
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY alembic.ini owners.yaml ./
COPY migrations migrations
COPY app app

# 임베딩 모델 캐시. compose 가 볼륨을 붙여 재배포해도 모델을 다시 받지 않게 한다
RUN useradd --system --no-create-home bot && mkdir /models && chown bot /models
USER bot

EXPOSE 8000
# API: 마이그레이션을 적용한 뒤 띄운다. 워커는 compose 에서 command 를 바꾼다
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
