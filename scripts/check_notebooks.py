"""Jupyter 노트북(.ipynb)에 실행 출력이 남아 있으면 실패한다.

출력(그래프 이미지, 로그)이 커밋되면 diff가 커지고, 리뷰가 어렵고,
경로나 토큰이 함께 올라갈 수 있다. check.sh 가 호출한다. 표준 라이브러리만 쓴다.

    python scripts/check_notebooks.py            추적 중인 노트북 전체
    python scripts/check_notebooks.py --staged   staged 노트북만

두 모드 모두 작업 폴더가 아니라 레포에 들어가는 내용(index)을 읽는다.
로컬 파일에는 출력을 남겨 두고, 커밋할 때만 비우면 통과한다.
"""

import json
import subprocess
import sys


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def notebook_paths(staged: bool) -> list[str]:
    if staged:
        out = git("diff", "--cached", "--name-only", "--diff-filter=ACM", "-z", "--", "*.ipynb")
    else:
        out = git("ls-files", "-z", "--", "*.ipynb")
    return [p for p in out.decode("utf-8").split("\0") if p]


def read_notebook(path: str) -> dict:
    return json.loads(git("show", f":{path}").decode("utf-8"))


def cells_with_output(nb: dict) -> list[int]:
    return [
        i
        for i, cell in enumerate(nb.get("cells", []), start=1)
        if cell.get("cell_type") == "code"
        and (cell.get("outputs") or cell.get("execution_count") is not None)
    ]


def main() -> int:
    # Windows Git Bash에서 한글이 깨지지 않게 출력 인코딩을 맞춘다
    sys.stdout.reconfigure(encoding="utf-8")
    staged = "--staged" in sys.argv[1:]
    bad = []
    for path in notebook_paths(staged):
        try:
            cells = cells_with_output(read_notebook(path))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            print(f"{path}: 노트북 형식을 읽지 못함 ({e})")
            bad.append(path)
            continue
        if cells:
            print(
                f"{path}: 출력이 남은 셀 {len(cells)}개 (셀 번호 {', '.join(map(str, cells[:10]))})"
            )
            bad.append(path)

    if bad:
        print()
        print("노트북 출력을 지운 뒤 다시 커밋하세요.")
        print("  VS Code: 노트북 위쪽 '...' > Clear All Outputs, 저장 후 git add")
        print("  JupyterLab: Edit > Clear Outputs of All Cells, 저장 후 git add")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
