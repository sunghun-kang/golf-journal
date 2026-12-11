# -*- coding: utf-8 -*-
"""자산앱 모닝 브리핑 메일 — 평일 아침 한 번, 이사님 Gmail 로 자기 자신에게 보낸다(2026-12-11(금) 「자동 발송도 해」).

- 먼저 asset_quotes_relay.main() 으로 시세·뉴스를 새로 받는다(Supabase __asset_quotes__ / __asset_news__).
- 표·색·문구는 앱 📰 오늘의 브리핑과 같은 꼴(인라인 CSS).
- 하루 한 번만: Supabase __asset_brief__ 에 보낸 날(KST)을 적고, 같은 날 또 불리면 건너뜀
  (GitHub 예약이 늦거나 겹쳐도 한 통만 가게 여러 시각에 걸어 둔다).
- 비밀값(환경변수): GMAIL_USER(보내고 받는 주소) · GMAIL_APP_PW(구글 「앱 비밀번호」 16자리) — 이사님이 GitHub 비밀값에 직접 넣음.
- --preview 파일경로 : 보내지 않고 HTML 만 파일로(기록도 안 남김)
"""
import os, sys, json, time, html, smtplib, datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asset_quotes_relay as R

BRIEF_ID = "__asset_brief__"
KST = datetime.timezone(datetime.timedelta(hours=9))
WD = "월화수목금토일"


def sb_get(row_id):
    rows = R.http_json(R.SB_URL + "/rest/v1/golf_posts?id=eq." + row_id + "&select=data", R.sb_headers())
    return (rows and rows[0] and rows[0]["data"]) or {}


def sb_put(row_id, data):
    body = json.dumps([{"id": row_id, "data": data,
                        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}]).encode()
    R.http_json(R.SB_URL + "/rest/v1/golf_posts", R.sb_headers(True), data=body, method="POST")


def short(n, k=14):
    n = str(n or "")
    return n if len(n) <= k else n[:k] + "…"


def pct(p):
    v = round(p or 0, 2)
    if v > 0:
        return "▲ +%.2f%%" % v, "#dc2626"
    if v < 0:
        return "▼ %.2f%%" % v, "#2563eb"
    return "0.00%", "#4b5563"


def px(it):
    return ("$%s" % format(it["price"], ",.2f")) if it["cur"] != "KRW" else ("%s원" % format(round(it["price"]), ","))


def hhmm(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, KST).strftime("%H:%M")


def build(now):
    qd, nd = sb_get(R.ROW_ID), sb_get(R.NEWS_ID)
    quotes, news, names = qd.get("quotes") or {}, nd.get("news") or {}, nd.get("names") or {}
    R.load_symbols()
    names = {**names, **R.NAMES}
    items = []
    for s, q in quotes.items():
        if not q.get("price"):
            continue
        items.append({"sym": s, "name": names.get(s, s), "price": q["price"], "pct": q.get("changePct") or 0,
                      "cur": q.get("currency") or ("KRW" if R.is_dom(s) else "USD"),
                      "stale": (now.timestamp() * 1000 - (q.get("t") or qd.get("t") or 0)) > 12 * 3600 * 1000})
    dom = sorted([i for i in items if i["cur"] == "KRW"], key=lambda i: -i["pct"])
    frn = sorted([i for i in items if i["cur"] != "KRW"], key=lambda i: -i["pct"])
    allv = sorted(items, key=lambda i: -i["pct"])
    up, dn = [i for i in allv if i["pct"] > 0], [i for i in allv if i["pct"] < 0][::-1]
    top = lambda arr, n: ", ".join("%s %s" % (short(i["name"]), pct(i["pct"])[0][2:]) for i in arr[:n])
    nowms = now.timestamp() * 1000
    fresh = lambda s: [a for a in (news.get(s) or []) if nowms - a["t"] < 24 * 3600 * 1000][:2]
    with_news = sorted([i for i in items if fresh(i["sym"])], key=lambda i: -abs(i["pct"]))
    ds = now.strftime("%Y-%m-%d") + "(" + WD[now.weekday()] + ")"
    E = html.escape

    summ = "보유 %d종목 중 오른 종목 %d · 내린 종목 %d." % (len(items), len(up), len(dn))
    if up:
        summ += "<br>많이 오른 종목: " + E(top(up, 3))
    if dn:
        summ += "<br>많이 내린 종목: " + E(top(dn, 3))
    summ += "<br>환율 %s원 · 시세 %s 기준" % (format(round(qd.get("fx") or 0), ","), hhmm(qd.get("t") or nowms))

    td = 'padding:8px 6px;border-bottom:1px solid #e5e7eb;'
    def row(i):
        t, c = pct(i["pct"])
        return ('<tr><td style="%stext-align:left;word-break:keep-all">%s<div style="color:#9ca3af;font-size:11px">%s%s</div></td>'
                '<td style="%stext-align:right;font-weight:bold;white-space:nowrap">%s</td>'
                '<td style="%stext-align:right;font-weight:bold;white-space:nowrap;color:%s">%s</td></tr>') % (
            td, E(short(i["name"], 18)), E(i["sym"]), ' · <span style="color:#b45309">옛 시세</span>' if i["stale"] else "",
            td, px(i), td, c, t)
    def grp(t, arr):
        if not arr:
            return ""
        return ('<tr><td colspan="3" style="padding:6px;text-align:left;background:#f8fafc;font-weight:bold;font-size:13px;color:#475569">%s %d종목</td></tr>' % (t, len(arr))
                + "".join(row(i) for i in arr))

    nh = ""
    for i in with_news:
        t, c = pct(i["pct"])
        nh += ('<div style="border-bottom:1px solid #e5e7eb;padding:16px 0"><div style="font-weight:bold;font-size:15px;margin-bottom:6px">'
               '%s · %s · <span style="color:%s">%s</span></div><ul style="margin:0;padding-left:18px">') % (E(short(i["name"], 18)), px(i), c, t)
        for a in fresh(i["sym"]):
            nh += ('<li style="margin:4px 0"><a href="%s" style="color:#1d4ed8;font-weight:bold;text-decoration:none">%s</a>'
                   '<div style="font-size:13px;color:#374151">%s · %s</div></li>') % (E(a["link"]), E(a["title"]), E(a.get("src") or ""), hhmm(a["t"]))
        nh += "</ul></div>"

    body = ('<div style="max-width:640px;margin:0 auto;font-family:\'Apple SD Gothic Neo\',\'Malgun Gothic\',sans-serif;color:#1f2937;line-height:1.6">'
            '<div style="background:#1e293b;color:#ffffff;padding:16px 18px;border-radius:10px 10px 0 0"><div style="font-size:13px;color:#cbd5e1">%s</div>'
            '<div style="font-size:19px;font-weight:bold;color:#ffffff">[AI 포트폴리오 모닝 브리핑]</div></div>'
            '<div style="background:#f8fafc;border-left:4px solid #3b82f6;padding:12px 16px;margin:12px 0;font-size:14px">%s</div>'
            '<div style="font-weight:bold;font-size:16px;margin:16px 0 6px">1. 종목별 시세</div>'
            '<table style="width:100%%;border-collapse:collapse;font-size:14px;table-layout:fixed"><colgroup><col><col style="width:30%%"><col style="width:27%%"></colgroup>'
            '<tr style="background:#f1f5f9"><th style="padding:8px 6px;text-align:left">종목명(티커)</th><th style="padding:8px 6px;text-align:right">최근 종가</th><th style="padding:8px 6px;text-align:right">등락률</th></tr>'
            '%s%s</table>'
            '<div style="font-weight:bold;font-size:16px;margin:20px 0 0">2. 종목별 오늘 뉴스</div>%s'
            '<div style="font-size:12px;color:#9ca3af;text-align:center;margin-top:24px">본 리포트는 AI가 수집한 정보 요약이며, 투자 판단의 최종 책임은 본인에게 있습니다.'
            '<br>뉴스 %s 기준 · 구글 뉴스 · 「내 자산」 앱 📰 에서도 볼 수 있어요</div></div>') % (
        ds, summ, grp("국내", dom), grp("해외", frn),
        nh or '<div style="padding:12px 0;color:#6b7280;font-size:13px">최근 24시간 안의 기사가 없어요</div>',
        hhmm(nd.get("t") or nowms))
    subj = "[AI 주식 비서] %s 포트폴리오 종가 및 핵심 뉴스 브리핑" % now.strftime("%Y-%m-%d")
    text = "%s\n오른 종목 %d · 내린 종목 %d\n▲ %s\n▼ %s" % (subj, len(up), len(dn), top(up, 5), top(dn, 5))
    return subj, body, text, len(items), sum(len(fresh(i["sym"])) for i in with_news)


def main():
    now = datetime.datetime.now(KST)
    preview = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "--preview" else None
    today = now.strftime("%Y-%m-%d")
    if not preview:
        if (sb_get(BRIEF_ID).get("sent") or "") == today:
            print("오늘은 이미 보냄 —", today)
            return
        user, pw = os.environ.get("GMAIL_USER", "").strip(), os.environ.get("GMAIL_APP_PW", "").replace(" ", "")
        if not user or not pw:
            print("GMAIL_USER / GMAIL_APP_PW 비밀값이 없음 — 안 보냄")
            sys.exit(1)
    try:
        R.main()                      # 시세·뉴스 새로 받기
    except SystemExit:
        pass
    except Exception as e:
        print("시세 새로 받기 실패(지난 값으로 만듦)", e)
    subj, body, text, n_items, n_news = build(now)
    print("종목", n_items, "뉴스", n_news)
    if preview:
        open(preview, "w", encoding="utf-8").write("<!doctype html><meta charset=utf-8><title>%s</title>%s" % (html.escape(subj), body))
        print("미리 보기 저장", preview)
        return
    msg = MIMEMultipart("alternative")
    msg["Subject"] = str(Header(subj, "utf-8"))
    msg["From"] = user
    msg["To"] = user
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(body, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(user, pw)
        s.sendmail(user, [user], msg.as_string())
    sb_put(BRIEF_ID, {"sent": today, "t": int(time.time() * 1000), "items": n_items, "news": n_news})
    print("메일 보냄", today)


if __name__ == "__main__":
    main()
