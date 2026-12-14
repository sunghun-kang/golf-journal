# -*- coding: utf-8 -*-
"""자산앱 시세 중계 — 이 PC 작업 스케줄러용(창 안 뜨는 pythonw).

까닭(2026-12-11(금)): GitHub 예약(asset-quotes.yml)이 6일 동안 11번만 돎(15분마다여야 함).
PC 가 켜져 있는 동안은 여기서 15분마다 같은 일을 한다(asset_quotes_relay.py 그대로 부름).
기록: %LOCALAPPDATA%/asset_quotes/log.txt (최근 300줄만 남김)
"""
import os, sys, io, time, traceback, contextlib

HERE = os.path.dirname(os.path.abspath(__file__))
LOGDIR = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "asset_quotes")
LOG = os.path.join(LOGDIR, "log.txt")
os.makedirs(LOGDIR, exist_ok=True)

buf = io.StringIO()
ok = True
with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
    sys.path.insert(0, HERE)
    # 26-12-14 이사님: 증권사 잔고로 보유수량 먼저 맞춤(키 없으면 조용히 건너뜀 · 실패해도 시세 중계는 계속)
    try:
        import asset_holdings_sync
        print("잔고:", end=" ")
        asset_holdings_sync.main()
    except Exception:
        print("잔고 맞춤 실패")
        traceback.print_exc()
    try:
        import asset_quotes_relay
        asset_quotes_relay.main()
    except SystemExit as e:
        ok = (e.code in (0, None))
    except Exception:
        ok = False
        traceback.print_exc()

stamp = time.strftime("%Y-%m-%d %H:%M:%S")
lines = [f"[{stamp}] {'OK' if ok else '실패'} " + " / ".join(l for l in buf.getvalue().splitlines() if l.strip())]
try:
    old = open(LOG, encoding="utf-8").read().splitlines()
except Exception:
    old = []
open(LOG, "w", encoding="utf-8").write("\n".join((old + lines)[-300:]) + "\n")
