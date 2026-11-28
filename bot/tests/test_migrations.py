import os
import subprocess
import sys
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parent.parent


def test_alembic_imports_app_package():
    # 컨테이너는 alembic 실행 파일로 마이그레이션을 돌린다. 이때 현재 폴더는 import 경로에 없다.
    # DB 는 없어도 된다: env.py 가 app 을 import 한 뒤 접속 단계에서 실패하면 충분하다
    script = (
        "import sys; sys.path.pop(0); sys.argv = ['alembic', 'upgrade', 'head'];"
        "from alembic.config import main; main()"
    )
    env = {
        **os.environ,
        "BOT_DATABASE_URL": "postgresql+psycopg://x:x@127.0.0.1:1/bot?connect_timeout=1",
        "PYTHONUTF8": "1",
    }
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=BOT_DIR,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )

    assert "No module named 'app'" not in result.stderr
    assert "OperationalError" in result.stderr
