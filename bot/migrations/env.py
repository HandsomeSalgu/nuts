"""DB 스키마 마이그레이션 (명세 6장). 적용: uv run alembic upgrade head

접속 주소는 환경 변수 BOT_DATABASE_URL 에서 읽는다.
봇은 패키지로 설치하지 않으므로 alembic.ini 의 prepend_sys_path 로 bot/ 을 import 경로에 넣어
아래의 app import 가 동작한다. alembic.ini 는 Windows 에서도 읽히도록 ASCII 로만 쓴다.
"""

import os

from alembic import context
from app.store import Base
from sqlalchemy import create_engine

target_metadata = Base.metadata


def run_migrations_online() -> None:
    engine = create_engine(os.environ["BOT_DATABASE_URL"])
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
