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
                s = str(h["symbol"]).strip()
                syms.add(s)
                NAMES.setdefault(s, str(h.get("name") or s).strip())
    return sorted(syms)


NAMES = {}
NEWS_ID = "__asset_news__"


def news_query(sym):
    """구글 뉴스 검색어: 종목 이름(괄호 설명은 뺌). 「SMHX (팹리스반도체)」 → SMHX"""
    n = NAMES.get(sym) or sym
    n = re.sub(r"\s*\(.*?\)\s*", " ", n).strip() or sym
    return n


def google_news(sym, max_n=2):
    """최근 24시간 한국어 기사 최대 2건 — 해외 종목도 한국어 기사로 받아 번역이 필요 없다(26-12-11)"""
    from email.utils import parsedate_to_datetime
    q = '"%s" when:1d' % news_query(sym)
    url = "https://news.google.com/rss/search?q=%s&hl=ko&gl=KR&ceid=KR:ko" % urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=12) as r:
        x = r.read().decode("utf-8", "replace")
    now = time.time()
    out = []
    for it in re.findall(r"<item>(.*?)</item>", x, re.S):
        def tag(t):
            m = re.search("<%s[^>]*>(.*?)</%s>" % (t, t), it, re.S)
            return (m.group(1) if m else "").replace("<![CDATA[", "").replace("]]>", "").strip()
        try:
            ts = parsedate_to_datetime(tag("pubDate")).timestamp()
        except Exception:
            continue
        if now - ts > 24 * 3600:          # 날짜 엄수: 24시간 넘은 기사는 버림
            continue
        title, src = tag("title"), tag("source")
        if src and title.endswith(" - " + src):
            title = title[: -len(" - " + src)]
        title = (title.replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
                 .replace("&lt;", "<").replace("&gt;", ">"))
        out.append({"title": title, "src": src, "link": tag("link"), "t": int(ts * 1000)})
    out.sort(key=lambda a: -a["t"])
    return out[:max_n]


def update_news(syms):
    """뉴스는 55분에 한 번만(구글 막힘 방지) — GitHub·PC 둘 다 돌아도 먼저 한 쪽만 받는다"""
    try:
        rows = http_json(SB_URL + "/rest/v1/golf_posts?id=eq." + NEWS_ID + "&select=data", sb_headers())
        prev = (rows and rows[0] and rows[0]["data"]) or {}
    except Exception:
        prev = {}
    if time.time() * 1000 - (prev.get("t") or 0) < 55 * 60 * 1000:
        print("뉴스는 최근에 받음 — 건너뜀")
        return
    news, fail = {}, 0
    def one(s):
        try:
            return s, google_news(s)
        except Exception as e:
            return s, e
    with ThreadPoolExecutor(4) as ex:
        for s, r in ex.map(one, syms):
            if isinstance(r, Exception):
                fail += 1
                if (prev.get("news") or {}).get(s):
                    news[s] = prev["news"][s]      # 못 받으면 지난 것 유지
            elif r:
                news[s] = r
    data = {"t": int(time.time() * 1000), "news": news, "names": {s: NAMES.get(s, s) for s in syms}}
    body = json.dumps([{"id": NEWS_ID, "data": data,
                        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}]).encode()
    http_json(SB_URL + "/rest/v1/golf_posts", sb_headers(True), data=body, method="POST")
    print("뉴스 저장", sum(len(v) for v in news.values()), "건 /", len(news), "종목 · 실패", fail)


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
            mt = m.get("regularMarketTime") or 0
            if p and mt and time.time() - mt > 5 * 86400:
                # 26-12-15: 하이젠알앤엠(160190.KQ)에 야후가 2024-07 값(9,940)을 줘서 앱에 옛 값이 「지금 시세」로 뜸
                print("야후 옛 값 버림", sym, time.strftime("%Y-%m-%d", time.localtime(mt)))
                return sym, None
            if p:
                return sym, {"price": p, "prevClose": pv, "change": p - pv, "changePct": (p - pv) / pv * 100 if pv else 0,
                             "currency": m.get("currency") or "USD", "source": "yahoo",
                             "at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.gmtime(m.get("regularMarketTime") or 0))}
        except Exception as e:
            err = e
    if not sym.endswith(".KS"):
        print("야후 실패", sym, err)
    return sym, None


def kis_quotes(codes):
    """26-12-15: PC 에 한투 키(brokers.json)가 있으면 네이버가 못 준 국내 시세를 한투 현재가로 받는다(조회 전용)."""
    out = {}
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import asset_holdings_sync as S
        c = (S.load_json(S.CFG, {}) or {}).get("kis") or {}
        if not (c.get("appkey") and c.get("appsecret")) or not codes:
            return out
        tk = S.token("kis", lambda: S.kis_issue(c))
    except Exception as e:
        print("한투 시세 준비 실패", e)
        return out
    for code in codes:
        h = {"authorization": "Bearer " + tk, "appkey": c["appkey"], "appsecret": c["appsecret"],
             "tr_id": "FHKST01010100", "custtype": "P"}
        url = S.KIS + "/uapi/domestic-stock/v1/quotations/inquire-price?" + urllib.parse.urlencode(
            {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code})
        for k in range(3):
            time.sleep(0.6)
            try:
                d, _ = S.http(url, "GET", h)
                o = d.get("output") or {}
                p, ch = numf(o.get("stck_prpr")), numf(o.get("prdy_vrss"))
                if p:
                    out[code] = {"price": p, "prevClose": p - ch, "change": ch, "changePct": numf(o.get("prdy_ctrt")),
                                 "currency": "KRW", "source": "kis",
                                 "at": time.strftime("%Y-%m-%dT%H:%M:%S+0900")}
                break
            except Exception as e:
                if ("EGW00215" in str(e) or "EGW00201" in str(e)) and k < 2:
                    time.sleep(2)
                    continue
                print("한투 시세 실패", code, str(e)[:80])
                break
    return out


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
    k_miss = [bare(s) for s in dom if s not in quotes]
    if k_miss:
        kq = kis_quotes(k_miss)
        for s in dom:
            if s not in quotes and bare(s) in kq:
                quotes[s] = kq[bare(s)]
        if kq:
            print("국내 한투 보강", len(kq), "/", len(k_miss))
    with ThreadPoolExecutor(8) as ex:
        for s, q in ex.map(yahoo_one, us + ["USDKRW=X"]):
            if q:
                quotes[s] = q
    # 26-12-11: 회사 PC 망에서는 네이버가 연결을 끊음(WinError 10054) → 못 받은 국내는 야후 .KS/.KQ 로 보강
    kr_miss = [s for s in dom if s not in quotes]
    if kr_miss:
        def yahoo_kr(s):
            for suf in (".KS", ".KQ"):
                _, q = yahoo_one(bare(s) + suf)
                if q:
                    q["currency"] = "KRW"
                    return s, q
            return s, None
        with ThreadPoolExecutor(8) as ex:
            for s, q in ex.map(yahoo_kr, kr_miss):
                if q:
                    quotes[s] = q
        print("국내 야후 보강", sum(1 for s in kr_miss if s in quotes), "/", len(kr_miss))
    fx = (quotes.pop("USDKRW=X", None) or {}).get("price") or 0
    now_ms = int(time.time() * 1000)
    for q in quotes.values():
        q["t"] = now_ms                      # 종목마다 받은 시각(26-12-11)
    if not quotes and not fx:
        print("하나도 못 받음 — 서버에 안 씀(옛 값 유지)")
        sys.exit(1)
    # 26-12-11: 회사 PC 에서 네이버가 연결을 끊어 55개 중 19개만 받았는데 통째로 덮어써 국내가 빠짐
    # → 못 받은 종목은 지난 값을 그 값이 받아진 시각(t) 그대로 남긴다. 앱이 종목별 t 로 「옛 시세」 판단
    miss = [s for s in syms if s not in quotes]
    fx_t = now_ms if fx else 0
    try:
        rows = http_json(SB_URL + "/rest/v1/golf_posts?id=eq." + ROW_ID + "&select=data", sb_headers())
        prev = (rows and rows[0] and rows[0]["data"]) or {}
        pq = prev.get("quotes") or {}
        for s in miss:
            if s in pq and pq[s].get("price"):
                q = dict(pq[s]); q.setdefault("t", prev.get("t") or 0); quotes[s] = q
        if not fx and prev.get("fx"):
            fx, fx_t = prev["fx"], prev.get("fx_t") or prev.get("t") or 0
    except Exception as e:
        print("지난 값 읽기 실패", e)
    data = {"t": now_ms, "fx": fx, "fx_t": fx_t, "quotes": quotes,
            "ok": len(syms) - len(miss), "want": len(syms), "miss": miss}
    print("받음", data["ok"], "/", len(syms), "환율", fx, "못 받음(지난 값 유지)", miss[:10])
    body = json.dumps([{"id": ROW_ID, "data": data,
                        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}]).encode()
    http_json(SB_URL + "/rest/v1/golf_posts", sb_headers(True), data=body, method="POST")
    print("Supabase 저장 완료", ROW_ID)
    try:
        update_news(syms)
    except Exception as e:
        print("뉴스 실패", e)


if __name__ == "__main__":
    main()
