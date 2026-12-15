# 내 자산 모닝 브리핑 예비 실행(평일 08:10 · 창 없음) — 2026-12-11
# 1) GitHub 메일 작업 한 번 더 부르기(하루 한 통은 스크립트가 지킴)  2) 카톡 「나와의 채팅」 200자 요약(이 PC 에서만)
# 2026-12-15(화) 메일 안 옴: 12-11 이후 08:10 호출이 한 번도 안 먹음(GitHub 예약도 11시간 늦음) → 다시 시도 + 기록
import subprocess, sys, os, time
D = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(D, "brief_log.txt")
gh = r"C:\Users\강성훈\AppData\Local\Microsoft\WinGet\Packages\GitHub.cli_Microsoft.Winget.Source_8wekyb3d8bbwe\bin\gh.exe"


def log(msg):
    try:
        old = open(LOG, encoding="utf-8").read().splitlines()[-200:]
    except Exception:
        old = []
    old.append("[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    open(LOG, "w", encoding="utf-8").write("\n".join(old) + "\n")


for n in range(1, 11):  # 네트워크가 늦게 올라와도 약 5분까지 다시 시도
    try:
        r = subprocess.run([gh, "workflow", "run", "asset-brief.yml", "-R", "sunghun-kang/golf-journal"],
                           creationflags=0x08000000, timeout=60, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            log("메일 작업 부름 %d번째 OK %s" % (n, (r.stdout or "").strip()))
            break
        log("메일 작업 부름 %d번째 실패 %s" % (n, ((r.stderr or "") + (r.stdout or "")).strip()[:200]))
    except Exception as e:
        log("메일 작업 부름 %d번째 오류 %s" % (n, str(e)[:200]))
    time.sleep(30)
py = os.path.join(os.path.dirname(sys.executable), "python.exe")
subprocess.run([py, "-X", "utf8", os.path.join(D, "asset_brief_kakao.py"), "send"], cwd=D, creationflags=0x08000000, timeout=240)
