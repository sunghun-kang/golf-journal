# -*- coding: utf-8 -*-
"""증권사 키 넣는 창 — 칸에 붙여 넣고 「저장」만 누르면 brokers.json 에 들어간다(2026-12-15(화) 이사님 「너무 어렵다」).
「연결 시험」 은 잔고를 조회만 해서 증권사마다 되는지/안 되는지를 쉬운 말로 보여 준다(서버는 안 고침).
"""
import os, sys, json, io, contextlib, threading, webbrowser
import tkinter as tk
from tkinter import ttk, messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "asset_quotes")
CFG = os.path.join(DIR, "brokers.json")
sys.path.insert(0, DIR)
sys.path.insert(0, HERE)

BROKERS = [
    ("kis", "① 한국투자증권", "https://apiportal.koreainvestment.com",
     [("appkey", "App Key"), ("appsecret", "App Secret"), ("account", "계좌번호 (예 12345678-01)")]),
    ("nh", "② NH투자증권 (나무)", "https://www.nhplug.com/intro",
     [("appkey", "앱키"), ("appsecret", "앱시크릿")]),
    ("toss", "③ 토스증권", "https://www.tossinvest.com",
     [("client_id", "client_id"), ("client_secret", "client_secret")]),
]
SECRET = {"appsecret", "client_secret"}


def load():
    try:
        return json.load(open(CFG, encoding="utf-8"))
    except Exception:
        import asset_holdings_sync as S
        return json.loads(json.dumps(S.TEMPLATE))


cfg = load()
root = tk.Tk()
root.title("내 자산 — 증권사 키 넣기")
root.geometry("760x640")
F = ("맑은 고딕", 11)
FB = ("맑은 고딕", 12, "bold")
ent = {}

tk.Label(root, text="증권사에서 받은 키를 아래 칸에 붙여 넣고 「저장」을 누르세요.\n(마우스 오른쪽 클릭 또는 Ctrl+V 로 붙여 넣기 · 되는 곳부터 하나씩 해도 됩니다)",
         font=F, justify="left", anchor="w").pack(fill="x", padx=16, pady=(14, 6))

for key, title, url, fields in BROKERS:
    box = tk.LabelFrame(root, text=" " + title + " ", font=FB, padx=10, pady=6)
    box.pack(fill="x", padx=16, pady=6)
    top = tk.Frame(box); top.pack(fill="x")
    tk.Button(top, text="키 받는 곳 열기", font=("맑은 고딕", 10), command=lambda u=url: webbrowser.open(u)).pack(side="right")
    if key == "toss":
        tk.Label(top, text="※ 토스 설정 → Open API → 「허용 IP 관리」에 182.208.91.210 등록", font=("맑은 고딕", 10), fg="#b45309").pack(side="left")
    c = cfg.get(key) or {}
    for f, lab in fields:
        row = tk.Frame(box); row.pack(fill="x", pady=2)
        tk.Label(row, text=lab, width=22, anchor="w", font=F).pack(side="left")
        e = tk.Entry(row, font=F, show="●" if f in SECRET else "")
        v = c.get(f) or ""
        if f == "account" and v == "12345678-01":
            v = ""
        e.insert(0, v)
        e.pack(side="left", fill="x", expand=True)
        menu = tk.Menu(e, tearoff=0)
        menu.add_command(label="붙여넣기", command=lambda e=e: e.event_generate("<<Paste>>"))
        e.bind("<Button-3>", lambda ev, m=menu: m.tk_popup(ev.x_root, ev.y_root))
        ent[(key, f)] = e

out = tk.Text(root, height=7, font=("맑은 고딕", 10), wrap="word", bg="#f8fafc")


def save(quiet=False):
    global cfg
    cfg = load()  # 창을 연 뒤 다른 곳에서 바뀐 설정(apply 등)을 덮지 않게 파일에서 다시 읽는다
    for (k, f), e in ent.items():
        cfg.setdefault(k, {})[f] = e.get().strip()
    os.makedirs(DIR, exist_ok=True)
    tmp = CFG + ".tmp"
    json.dump(cfg, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, CFG)
    if not quiet:
        messagebox.showinfo("저장", "저장했어요.\n이제 「연결 시험」을 눌러 보세요.")


def say(t):
    out.insert("end", t + "\n"); out.see("end")


def test():
    save(quiet=True)
    out.delete("1.0", "end")
    say("연결 시험 중… (잔고 조회만 하고 앱은 안 고칩니다)")
    btn_t.config(state="disabled")

    def run():
        import importlib, asset_holdings_sync as S
        importlib.reload(S)
        names = {"kis": "한국투자", "nh": "NH", "toss": "토스"}
        for key, fn, need in [("kis", S.kis_fetch, ("appkey", "appsecret")), ("nh", S.nh_fetch, ("appkey", "appsecret")),
                              ("toss", S.toss_fetch, ("client_id", "client_secret"))]:
            c = cfg.get(key) or {}
            if not all(c.get(k) for k in need):
                root.after(0, say, "· %s: 키 아직 안 넣음" % names[key]); continue
            try:
                got = fn(c)
                msg = ", ".join("%s %d종목" % (k, len(v)) for k, v in got.items())
                root.after(0, say, "✅ %s: 연결됨 — %s" % (names[key], msg))
            except Exception as e:
                s = str(e)
                why = ("허용 IP 에 182.208.91.210 을 등록해 주세요" if "ip" in s.lower() and "403" in s else
                       "키가 틀렸거나 아직 승인 전이에요" if any(x in s for x in ("401", "403", "invalid", "EGW")) else s[:120])
                root.after(0, say, "❌ %s: 안 됨 — %s" % (names[key], why))
        root.after(0, say, "끝. Claude 에게 「키 넣었어」 라고 말해 주세요.")
        root.after(0, lambda: btn_t.config(state="normal"))
    threading.Thread(target=run, daemon=True).start()


bar = tk.Frame(root); bar.pack(fill="x", padx=16, pady=8)
tk.Button(bar, text="저장", font=FB, width=10, command=save).pack(side="left")
btn_t = tk.Button(bar, text="연결 시험", font=FB, width=10, command=test)
btn_t.pack(side="left", padx=8)
tk.Button(bar, text="닫기", font=F, width=8, command=root.destroy).pack(side="right")
out.pack(fill="both", expand=True, padx=16, pady=(0, 14))
root.mainloop()
