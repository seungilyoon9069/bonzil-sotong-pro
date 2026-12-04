"""zip 패키지에 개인정보·API 키·절대경로가 들어갔는지 검사한다.

실행: python devtest/test_package.py [zip경로]
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ZIP = ROOT.parent.parent / "downloads" / "bonzil-sotong-pro.zip"

BAD_PATTERNS = {
    "Gemini 키": re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    "Anthropic 키": re.compile(r"sk-ant-[0-9A-Za-z_\-]{10,}"),
    "OpenAI 키": re.compile(r"sk-[0-9A-Za-z]{20,}"),
    "GitHub 토큰": re.compile(r"gh[pousr]_[0-9A-Za-z]{20,}"),
    "개인 휴대폰 번호": re.compile(r"01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}"),
    "작업 절대경로": re.compile("/work" + "space/|C:\\\\Users\\\\"),
}
REQUIRED = [
    "설치.bat", "실행.bat", "종료.bat", "run_hidden.vbs", "사용설명서.txt", "README.md", "requirements.txt",
    ".env.example", "version.json", "app/main.py", "app/updater.py",
    "devtest/test_updater.py", "devtest/export_github.py", "app/server.py", "app/memo.py", "app/briefing.py",
    "app/reply.py", "app/llm.py", "app/studio.py", "app/kakao.py", "app/diag.py",
    "app/live.py", "app/clients.py", "app/contract.py", "app/hwp_fill.py", "app/stop.py",
    "app/template.py", "app/lodging_texts.json", "app/kakao-reply-manual.md",
    "web/index.html", "web/analyze.js", "web/core.js", "web/home.js", "web/calendar.js",
    "web/secretary.js", "web/diagnosis.js", "web/send.js", "web/fee.js", "web/settings.js",
    "web/zz.js", "web/alerts.js", "web/contract.js", "web/contract-hwp.js", "web/contract-templates.js",
    "web/style.css", "assets/zz/manifest.json", "devtest/test_hwp_fill.py",
    "samples/gyeongju_facts.json", "samples/gyeongju_report.json",
    "assets/fonts/Pretendard-Regular.woff2",
]
FORBIDDEN_DIRS = ("data/", "output/", "backups/", "__pycache__/", ".venv/")
TEXT_EXT = {".py", ".html", ".css", ".js", ".json", ".md", ".txt", ".bat", ".example", ".yml", ".yaml"}


def main() -> int:
    zp = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_ZIP
    if not zp.exists():
        print("zip이 없습니다:", zp)
        return 1
    names = set()
    problems = []
    total = 0
    with zipfile.ZipFile(zp) as z:
        for info in z.infolist():
            name = info.filename
            if name.startswith("bonzil-sotong-pro/"):
                name = name.split("/", 1)[1]
            names.add(name)
            total += info.file_size
            if info.filename.endswith("/"):
                continue
            if Path(info.filename).name == ".env":
                problems.append(f"설정 파일 포함: {info.filename}")
            if any(info.filename.startswith(d) for d in FORBIDDEN_DIRS):
                problems.append(f"제외 대상 포함: {info.filename}")
            ext = Path(info.filename).suffix.lower()
            if ext not in TEXT_EXT:
                continue
            data = z.read(info).decode("utf-8", "ignore")
            for label, pat in BAD_PATTERNS.items():
                for m in pat.findall(data)[:3]:
                    if label == "개인 휴대폰 번호" and "****" in m:
                        continue
                    problems.append(f"{label}: {info.filename} → {m[:40]}")
    for r in REQUIRED:
        if r not in names:
            problems.append(f"필수 파일 누락: {r}")
    print(f"파일 {len(names)}개 · 압축 전 {total/1024/1024:.1f}MB · zip {zp.stat().st_size/1024/1024:.1f}MB")
    if problems:
        print("문제 발견:")
        for p in problems:
            print(" -", p)
        return 1
    print("개인정보·키·절대경로 이상 없음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
