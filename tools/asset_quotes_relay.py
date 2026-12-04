# -*- coding: utf-8 -*-
"""자산앱(portfolio-web) 시세 중계 — GitHub Actions 가 15분마다 돌린다.

까닭(2026-12-03(목)): 폰 브라우저는 네이버·야후를 바로 못 부른다(CORS). 무료 중계 8곳이 모두 막힘
(allorigins·codetabs 시간초과, corsproxy.io 401, 나머지 403·429) → 국내·해외 시세를 하나도 못 받음.

하는 일:
 1) Supabase golf_posts 의 __asset_port__ (앱이 올린 보유내역)에서 종목 코드만 읽는다(금액은 안 씀)
 2) 국내 = 네이버 실시간 묶음 · 해외·환율 = 야후 차트
 3) 결과를 golf_posts id=__asset_quotes__ 한 줄에 쓴다 → 앱이 제일 먼저 읽음
표준 라이브러리만 쓴다.
"""
import json, os, sys, time, urllib.request, urllib.parse, re
from concurrent.futures import ThreadPoolExecutor

SB_URL = os.environ.get("SB_URL", "https://qnbpavvcpxjhccppiqav.supabase.co")
SB_KEY = os.environ.get("SB_KEY", "sb_publishable_OtaDk4iYFhZJs5GBUz7btw_mOtE5MJP")  # 앱에 이미 공개된 publishable 키
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
ROW_ID = "__asset_quotes__"


def http_json(url, headers=None, data=None, method=None, timeout=15):
    h = {"User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h, data=data, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        return json.loads(body) if body else None


def sb_headers(post=False):
    h = {"apikey": SB_KEY, "Authorization": "Bearer " + SB_KEY}
    if post:
        h.update({"Content-Type": "application/json", "Prefer": "resolution=merge-duplicates,return=minimal"})
    return h


def is_dom(s):
    return re.fullmatch(r"[0-9][0-9A-Z]{5}", (s or "").upper()) is not None


def bare(s):
    return re.sub(r"\.(KS|KQ)$", "", (s or "").upper())


def load_symbols():
    rows = http_json(SB_URL + "/rest/v1/golf_posts?id=eq.__asset_port__&select=data", sb_headers())
    port = (rows and rows[0] and rows[0]["data"] or {}).get("port") or {}
    syms = set()
    for a in port.get("accounts") or []:
        for h in a.get("holdings") or []:
            if h.get("symbol"):
                syms.add(str(h["symbol"]).strip())
    return sorted(syms)


def numf(v):
    try:
        return float(str(v).replace(",", ""))
    except Exception:
        return 0.0


def naver_batch(codes):
    out = {}
    for i in range(0, len(codes), 30):
        grp = codes[i:i + 30]
        try:
            raw = http_json("https://polling.finance.naver.com/api/realtime/domestic/stock/" + ",".join(grp),
                            {"Referer": "https://finance.naver.com/"})
        except Exception as e:
            print("네이버 실패", grp[:3], e)
            continue
        for d in raw.get("datas") or []:
            code = str(d.get("itemCode") or d.get("cd") or "").upper()
            price = numf(d.get("closePriceRaw") or d.get("closePrice") or d.get("nv"))
            change = numf(d.get("compareToPreviousClosePriceRaw") or d.get("compareToPreviousClosePrice") or d.get("cv"))
            cr = numf(d.get("fluctuationsRatioRaw") or d.get("fluctuationsRatio") or d.get("cr"))
            dirc = str((d.get("compareToPreviousPrice") or {}).get("code") or d.get("rf") or "3")
            if dirc in ("4", "5"):
                change, cr = -abs(change), -abs(cr)
            if code and price:
                out[code] = {"price": price, "prevClose": price - change, "change": change, "changePct": cr,
                             "currency": "KRW", "source": "naver",
                             "at": d.get("localTradedAt") or ""}
    return out


def yahoo_one(sym):
    for host in ("query1", "query2"):
        try:
            raw = http_json("https://%s.finance.yahoo.com/v8/finance/chart/%s?interval=1d&range=1d"
                            % (host, urllib.parse.quote(sym)))
            m = raw["chart"]["result"][0]["meta"]
            p = m.get("regularMarketPrice")
            pv = m.get("chartPreviousClose") or m.get("previousClose") or p
            if p:
                return sym, {"price": p, "prevClose": pv, "change": p - pv, "changePct": (p - pv) / pv * 100 if pv else 0,
                             "currency": m.get("currency") or "USD", "source": "yahoo",
                             "at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.gmtime(m.get("regularMarketTime") or 0))}
        except Exception as e:
            err = e
    print("야후 실패", sym, err)
    return sym, None


def main():
    syms = load_symbols()
    dom = [s for s in syms if is_dom(s)]
    us = [s for s in syms if not is_dom(s)]
    print("종목", len(syms), "국내", len(dom), "해외", len(us))
    quotes = {}
    kr = naver_batch([bare(s) for s in dom])
    for s in dom:
        if bare(s) in kr:
            quotes[s] = kr[bare(s)]
    with ThreadPoolExecutor(8) as ex:
        for s, q in ex.map(yahoo_one, us + ["USDKRW=X"]):
            if q:
                quotes[s] = q
    fx = (quotes.pop("USDKRW=X", None) or {}).get("price") or 0
    now_ms = int(time.time() * 1000)
    data = {"t": now_ms, "fx": fx, "quotes": quotes,
            "ok": len(quotes), "want": len(syms), "miss": [s for s in syms if s not in quotes]}
    print("받음", len(quotes), "/", len(syms), "환율", fx, "못 받음", data["miss"][:10])
    if not quotes and not fx:
        print("하나도 못 받음 — 서버에 안 씀(옛 값 유지)")
        sys.exit(1)
    body = json.dumps([{"id": ROW_ID, "data": data,
                        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}]).encode()
    http_json(SB_URL + "/rest/v1/golf_posts", sb_headers(True), data=body, method="POST")
    print("Supabase 저장 완료", ROW_ID)


if __name__ == "__main__":
    main()
