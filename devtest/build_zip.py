"""배포용 zip 만들기 (downloads/bonzil-sotong-pro.zip).

개인정보·작업 폴더(_zz_source, shots, data, output, backups)는 넣지 않는다.
GitHub 공개 저장소(devtest/export_github.py)도 같은 목록을 쓴다.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZIP = ROOT.parent.parent / "downloads" / "bonzil-sotong-pro.zip"
INCLUDE_DIRS = ["app", "web", "assets", "samples", "devtest"]
INCLUDE_FILES = ["README.md", "requirements.txt", ".env.example", "version.json", "사용설명서.txt",
                 "설치.bat", "실행.bat", "종료.bat", "run_hidden.vbs"]
SKIP_DIRS = {"__pycache__", "_zz_source", "shots", "work", "tmp", ".venv", "data", "output", "backups"}
SKIP_SUFFIX = {".pyc", ".pyo", ".log"}
SKIP_NAMES = {"_smoke_memo.txt", "_drawer_memo.txt", "_ui_memo.txt"}


def collect_files() -> list[Path]:
    """배포해도 되는 파일만. zip 과 GitHub 저장소가 이 함수 하나를 같이 쓴다."""
    files: list[Path] = []
    for name in INCLUDE_FILES:
        p = ROOT / name
        if p.exists():
            files.append(p)
    for d in INCLUDE_DIRS:
        base = ROOT / d
        for p in sorted(base.rglob("*")):
            if not p.is_file():
                continue
            parts = set(p.relative_to(ROOT).parts)
            if parts & SKIP_DIRS or p.suffix in SKIP_SUFFIX or p.name in SKIP_NAMES:
                continue
            files.append(p)
    return files


def main() -> int:
    files = collect_files()
    ZIP.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            z.write(p, p.relative_to(ROOT).as_posix())
    total = sum(p.stat().st_size for p in files)
    print(f"{len(files)}개 파일 · 압축 전 {total/1024/1024:.1f}MB · zip {ZIP.stat().st_size/1024/1024:.1f}MB")
    print(ZIP)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
