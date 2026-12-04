"""실행 진입점. 실행.bat 이 이 파일을 부른다."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def main() -> None:
    from app import config, server
    config.ensure_dirs()
    if not config.ENV_PATH.exists():
        example = ROOT / ".env.example"
        if example.exists():
            config.ENV_PATH.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
    server.serve()


if __name__ == "__main__":
    main()
