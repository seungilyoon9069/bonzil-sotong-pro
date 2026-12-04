"""GitHub 공개 저장소(seungilyoon9069/bonzil-sotong-pro)에 올릴 깨끗한 폴더 만들기.

`devtest/build_zip.py` 와 똑같은 파일 목록만 복사한다.
data/ · output/ · backups/ · work/ · devtest/_ui_memo.txt · .env 는 절대 들어가지 않는다.

실행: python devtest/export_github.py [대상폴더]
      (기본: 작업 폴더 밖 .gh-sotong-pro)
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from devtest.build_zip import collect_files  # noqa: E402

GITIGNORE = """# 개인 설정·실행 데이터 (절대 올리지 않는다)
.env
data/
output/
backups/
work/
downloads/

# 개발 환경
.venv/
__pycache__/
*.pyc
*.pyo
devtest/shots/
devtest/_smoke_memo.txt
devtest/_ui_memo.txt
devtest/_drawer_memo.txt
devtest/_zz_source/
"""


def main() -> int:
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / ".gh-sotong-pro"
    dest.mkdir(parents=True, exist_ok=True)
    # .git 은 남기고 작업 파일만 새로 깐다(이미 올린 저장소에 이어서 push 할 수 있게).
    for p in dest.iterdir():
        if p.name == ".git":
            continue
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
    files = collect_files()
    for p in files:
        rel = p.relative_to(ROOT)
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, out)
    (dest / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    total = sum(p.stat().st_size for p in files)
    print(f"{len(files)}개 파일 · {total/1024/1024:.1f}MB → {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
