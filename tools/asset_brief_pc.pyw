# 내 자산 모닝 브리핑 예비 실행(평일 08:10 · 창 없음) — 2026-12-11
# 1) GitHub 메일 작업 한 번 더 부르기(하루 한 통은 스크립트가 지킴)  2) 카톡 「나와의 채팅」 200자 요약(이 PC 에서만)
import subprocess, sys, os
D = os.path.dirname(os.path.abspath(__file__))
gh = r"C:\Users\강성훈\AppData\Local\Microsoft\WinGet\Packages\GitHub.cli_Microsoft.Winget.Source_8wekyb3d8bbwe\bin\gh.exe"
try:
    subprocess.run([gh, "workflow", "run", "asset-brief.yml", "-R", "sunghun-kang/golf-journal"], creationflags=0x08000000, timeout=60)
except Exception:
    pass
py = os.path.join(os.path.dirname(sys.executable), "python.exe")
subprocess.run([py, "-X", "utf8", os.path.join(D, "asset_brief_kakao.py"), "send"], cwd=D, creationflags=0x08000000, timeout=240)
