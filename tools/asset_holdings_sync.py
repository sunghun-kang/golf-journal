# -*- coding: utf-8 -*-
"""자산앱 보유수량 자동 맞춤 — 증권사 공식 Open API 로 잔고를 「조회만」 해서 앱 수량·매수가를 고친다.

까닭(2026-12-14(월) 이사님): 「내가 입력하는거는 의미없어」 → 한국투자 · NH(PLUG) · 토스 세 곳 잔고 자동 연동.
주문 API 는 하나도 부르지 않는다(토큰 · 계좌목록 · 잔고 조회만).

설정: %LOCALAPPDATA%/asset_quotes/brokers.json (키는 이사님이 직접 넣음 · 저장소에 올리지 않음)
  "apply": false 면 서버에 안 쓰고 바뀔 내용만 holdings_preview.txt 에 남긴다(첫 확인용).
토큰 저장: tokens.json (토스는 다시 받으면 이전 토큰이 바로 죽고, 한국투자는 받을 때마다 알림톡이 와서 재사용 필수)
서버에 쓰기 전 원래 보유내역을 port_backup/ 에 남긴다(최근 60개).

실행:
  python asset_holdings_sync.py            # 평소(15분 예약에서도 이것)
  python asset_holdings_sync.py --probe    # 응답 칸 이름만 찍기(값 없이) — 칸 이름 확인용
"""
import json, os, sys, time, datetime, urllib.request, urllib.parse, urllib.error
from decimal import Decimal, InvalidOperation

DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.dirname(os.path.abspath(__file__))), "asset_quotes")
CFG = os.path.join(DIR, "brokers.json")
TOK = os.path.join(DIR, "tokens.json")
PREVIEW = os.path.join(DIR, "holdings_preview.txt")
BACKUP = os.path.join(DIR, "port_backup")
SB_URL = "https://qnbpavvcpxjhccppiqav.supabase.co"
SB_KEY = "sb_publishable_OtaDk4iYFhZJs5GBUz7btw_mOtE5MJP"  # 앱에 이미 공개된 publishable 키
PROBE = "--probe" in sys.argv

TEMPLATE = {
    "apply": False,
    "kis": {"appkey": "", "appsecret": "", "account": "12345678-01",
            "dom_to": "한국투자(국내)", "ovs_to": "한국투자(해외)"},
    "nh": {"appkey": "", "appsecret": "", "account": "", "to": "NH투자증권"},
    "toss": {"client_id": "", "client_secret": "", "to": "토스증권"},
}


# ---------- 공통 ----------
def http(url, method="GET", headers=None, body=None, form=None, timeout=20):
    h = dict(headers or {})
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        h.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        h.setdefault("Content-Type", "application/json; charset=UTF-8")
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return (json.loads(raw) if raw else {}), dict(r.headers)
    except urllib.error.HTTPError as e:
        msg = e.read()[:300].decode("utf-8", "replace")
        raise RuntimeError("HTTP %s %s" % (e.code, msg))


def dec(v):
    try:
        return Decimal(str(v).replace(",", "").strip() or "0")
    except InvalidOperation:
        return Decimal(0)


def pick(d, *names):
    for n in names:
        if n in d and d[n] not in (None, ""):
            return d[n]
    return None


def load_json(p, default):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return default


def save_json(p, d):
    tmp = p + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def probe(tag, rows):
    if PROBE:
        keys = sorted(rows[0].keys()) if rows and isinstance(rows[0], dict) else []
        print("[probe] %s 줄 %d개 · 칸: %s" % (tag, len(rows or []), ", ".join(keys)))


def token(name, issue):
    """저장해 둔 토큰을 다시 쓴다(만료 10분 전까지)."""
    toks = load_json(TOK, {})
    t = toks.get(name) or {}
    if t.get("v") and t.get("exp", 0) - 600 > time.time():
        return t["v"]
    v, life = issue()
    toks[name] = {"v": v, "exp": time.time() + life}
    save_json(TOK, toks)
    return v


def drop_token(name):
    toks = load_json(TOK, {})
    toks.pop(name, None)
    save_json(TOK, toks)


def norm_sym(sym):
    s = str(sym or "").strip().upper()
    if len(s) == 7 and s[0] == "A" and s[1].isdigit():  # 국내 표준코드 앞 A (예: A005930)
        s = s[1:]
    return s


def H(sym, name, qty, avg):
    return {"symbol": norm_sym(sym), "name": str(name or sym).strip(), "qty": qty, "avg": avg}


# ---------- 한국투자증권 KIS ----------
KIS = "https://openapi.koreainvestment.com:9443"


def kis_issue(c):
    d, _ = http(KIS + "/oauth2/tokenP", "POST", {"Accept": "text/plain", "charset": "UTF-8"},
                {"grant_type": "client_credentials", "appkey": c["appkey"], "appsecret": c["appsecret"]})
    return d["access_token"], 23 * 3600


def kis_fetch(c):
    tk = token("kis", lambda: kis_issue(c))
    acct = c["account"].replace("-", "")
    cano, prd = acct[:8], acct[8:10] or "01"

    def pages(path, trid, params, fk, nk):
        out, cont = [], ""
        for _ in range(20):
            h = {"authorization": "Bearer " + tk, "appkey": c["appkey"], "appsecret": c["appsecret"],
                 "tr_id": trid, "custtype": "P", "tr_cont": cont}
            for k in range(4):  # 신규 고객은 초당 호출 제한이 빡빡하다(EGW00215) — 쉬었다 다시
                time.sleep(1.2)
                try:
                    d, rh = http(KIS + path + "?" + urllib.parse.urlencode(params), "GET", h)
                    break
                except RuntimeError as e:
                    if "EGW00215" not in str(e) or k == 3:
                        raise
                    time.sleep(2 * (k + 1))
            if str(d.get("rt_cd", "0")) != "0":
                raise RuntimeError("KIS %s %s" % (d.get("msg_cd"), d.get("msg1")))
            o1 = d.get("output1") or []
            out += o1 if isinstance(o1, list) else [o1]
            tc = rh.get("tr_cont") or rh.get("Tr_cont") or ""
            if tc not in ("M", "F"):
                break
            cont = "N"
            params[fk.upper()] = d.get(fk, "")
            params[nk.upper()] = d.get(nk, "")
        return out

    dom = pages("/uapi/domestic-stock/v1/trading/inquire-balance", "TTTC8434R",
                {"CANO": cano, "ACNT_PRDT_CD": prd, "AFHR_FLPR_YN": "N", "OFL_YN": "", "INQR_DVSN": "02",
                 "UNPR_DVSN": "01", "FUND_STTL_ICLD_YN": "N", "FNCG_AMT_AUTO_RDPT_YN": "N", "PRCS_DVSN": "00",
                 "CTX_AREA_FK100": "", "CTX_AREA_NK100": ""}, "ctx_area_fk100", "ctx_area_nk100")
    probe("한국투자 국내", dom)
    ovs = pages("/uapi/overseas-stock/v1/trading/inquire-balance", "TTTS3012R",
                {"CANO": cano, "ACNT_PRDT_CD": prd, "OVRS_EXCG_CD": "NASD", "TR_CRCY_CD": "USD",
                 "CTX_AREA_FK200": "", "CTX_AREA_NK200": ""}, "ctx_area_fk200", "ctx_area_nk200")
    probe("한국투자 해외", ovs)
    D = [H(pick(r, "pdno"), pick(r, "prdt_name"), dec(pick(r, "hldg_qty")), dec(pick(r, "pchs_avg_pric")))
         for r in dom if pick(r, "pdno")]
    O = [H(pick(r, "ovrs_pdno"), pick(r, "ovrs_item_name"), dec(pick(r, "ovrs_cblc_qty")), dec(pick(r, "pchs_avg_pric")))
         for r in ovs if pick(r, "ovrs_pdno")]
    return {c.get("dom_to") or "한국투자(국내)": D, c.get("ovs_to") or "한국투자(해외)": O}


# ---------- NH투자증권 PLUG ----------
NH = "https://api.nhplug.com:8443"


def nh_fetch(c):
    def issue():
        q = urllib.parse.urlencode({"appkey": c["appkey"], "appsecretkey": c["appsecret"],
                                    "grant_type": "client_credentials", "scope": "oob"})
        d, _ = http(NH + "/oauth2/token?" + q, "POST", {"content-type": "application/x-www-form-urlencoded"}, None)
        return d["access_token"], min(int(d.get("expires_in") or 86400), 86400) - 600
    tk = token("nh", issue)
    hd = {"authorization": "Bearer " + tk}

    def call(path, inp):
        rows, cts = [], ""
        for _ in range(20):
            h = dict(hd)
            if cts:
                h["cts"] = cts
            d, rh = http(NH + path, "POST", h, {"Input_0": inp})
            o = d.get("Output_1")
            rows += o if isinstance(o, list) else ([o] if o else [])
            if path == "/n2/acctinfo":
                return d
            ncts, flag = rh.get("cts") or "", (rh.get("cts_flag") or "N")
            if flag == "N" or not ncts or ncts == cts:
                break
            cts = ncts
        return rows

    acct = (c.get("account") or "").replace("-", "")
    if not acct:
        a = call("/n2/acctinfo", {})
        lst = [x for x in (a.get("Output_0") or []) if str(x.get("acct_type")) in ("01", "02")]
        if len(lst) != 1:
            raise RuntimeError("NH 계좌가 %d개 — brokers.json 의 nh.account 에 계좌번호를 넣어 주세요" % len(lst))
        acct = lst[0]["acct_no"]
    dom = call("/krstock/inquiry/v1/balance", {"act_no": acct, "bnc_bse_cd": "5", "ltg_aot_dit_cd": "9",
                                                "aet_bse": "2", "qut_dit_cd": "UNT", "aly_qut_cd": "1"})
    probe("NH 국내", dom)
    ovs = call("/gbstock/inquiry/v1/balance", {"act_no": acct, "qut_iqr_dit_cd": "9", "fc_sec_trd_nat_cd": "200",
                                                "cur_cd": "USD", "xns_dit_cd": "1"})
    probe("NH 해외", ovs)
    out = [H(pick(r, "iem_cd"), pick(r, "iem_nm"), dec(pick(r, "itg_bnc_qty", "rsdl_qty")), dec(pick(r, "phs_pr")))
           for r in dom if pick(r, "iem_cd")]
    # 해외 칸 이름은 공식 예제에 없어 후보로 찾는다 — 못 찾으면 해외는 손대지 않음(아래 safe 규칙)
    for r in ovs:
        sym = pick(r, "iem_cd", "fc_iem_cd", "smb_cd", "tck_cd", "fc_sec_cd")
        if sym:
            out.append(H(sym, pick(r, "iem_nm", "fc_iem_nm", "eng_iem_nm"),
                         dec(pick(r, "itg_bnc_qty", "bnc_qty", "rsdl_qty", "hld_qty")),
                         dec(pick(r, "phs_pr", "avr_phs_pr", "phs_avr_pr", "fc_phs_pr"))))
    return {c.get("to") or "NH투자증권": out}


# ---------- 토스증권 ----------
TOSS = "https://openapi.tossinvest.com"


def toss_fetch(c):
    def issue():
        d, _ = http(TOSS + "/oauth2/token", "POST", form={"grant_type": "client_credentials",
                                                          "client_id": c["client_id"], "client_secret": c["client_secret"]})
        return d["access_token"], int(d.get("expires_in") or 3600) - 600
    tk = token("toss", issue)
    hd = {"Authorization": "Bearer " + tk, "Accept": "application/json"}
    seq = c.get("account_seq")
    if not seq:
        d, _ = http(TOSS + "/api/v1/accounts", "GET", hd)
        r = d.get("result")
        lst = r if isinstance(r, list) else ([r] if r else [])
        lst = [x for x in lst if x.get("accountType") in (None, "BROKERAGE")]
        if len(lst) != 1:
            raise RuntimeError("토스 계좌가 %d개 — brokers.json 의 toss.account_seq 를 넣어 주세요" % len(lst))
        seq = lst[0]["accountSeq"]
    d, _ = http(TOSS + "/api/v1/holdings", "GET", dict(hd, **{"X-Tossinvest-Account": str(seq)}))
    items = (d.get("result") or {}).get("items") or []
    probe("토스", items)
    out = [H(pick(r, "symbol"), pick(r, "name"), dec(pick(r, "quantity")), dec(pick(r, "averagePurchasePrice")))
           for r in items if pick(r, "symbol")]
    return {c.get("to") or "토스증권": out}


# ---------- 앱 보유내역에 합치기 ----------
def sb_get(row):
    req = urllib.request.Request(SB_URL + "/rest/v1/golf_posts?id=eq.%s&select=data" % row,
                                 headers={"apikey": SB_KEY, "Authorization": "Bearer " + SB_KEY})
    with urllib.request.urlopen(req, timeout=20) as r:
        a = json.loads(r.read())
    return (a and a[0] and a[0]["data"]) or {}


def sb_put(row, data):
    body = json.dumps([{"id": row, "data": data, "updated_at": now_iso()}]).encode("utf-8")
    req = urllib.request.Request(SB_URL + "/rest/v1/golf_posts", data=body, method="POST", headers={
        "apikey": SB_KEY, "Authorization": "Bearer " + SB_KEY, "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal"})
    urllib.request.urlopen(req, timeout=20).read()


def now_iso():  # 앱 nowISO() 와 같은 꼴(문자열 비교로 새것 판단)
    t = datetime.datetime.now(datetime.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (t.microsecond // 1000)


def num(x):
    f = float(x)
    return int(f) if f == int(f) else round(f, 6)


def merge_account(acc, items):
    """종목(symbol 있는 것)만 증권사 값으로 바꾼다. 예금·CMA·신기술조합 같은 고정 항목은 그대로."""
    old = acc.get("holdings") or []
    res, seen, log, agg = [], set(), [], {}
    for it in items:  # 같은 종목이 두 줄이면 수량 합치고 매수가는 가중평균
        if it["qty"] <= 0:
            continue
        a = agg.setdefault(it["symbol"], {"name": it["name"], "qty": Decimal(0), "amt": Decimal(0)})
        a["qty"] += it["qty"]
        a["amt"] += it["qty"] * it["avg"]
    for h in old:  # 앱에 있던 차례 그대로 · 고정 항목은 제자리
        s = norm_sym(h.get("symbol"))
        if not s:
            res.append(h)
            continue
        if s in agg and s not in seen:
            a = agg[s]
            nq, na = num(a["qty"]), num(a["amt"] / a["qty"])
            if float(h.get("qty") or 0) != nq or abs(float(h.get("avgPrice") or 0) - na) > 1e-6:
                log.append("  고침 %s %s: 수량 %s→%s · 평단 %s→%s" % (s, h.get("name") or s, h.get("qty"), nq, h.get("avgPrice"), na))
            n2 = dict(h)
            n2["qty"], n2["avgPrice"] = nq, na
            res.append(n2)
            seen.add(s)
        else:
            log.append("  뺌   %s %s (증권사 잔고에 없음 · 앱 수량 %s)" % (s, h.get("name") or s, h.get("qty")))
    for s, a in agg.items():
        if s not in seen:
            res.append({"symbol": s, "name": a["name"], "qty": num(a["qty"]), "avgPrice": num(a["amt"] / a["qty"])})
            log.append("  새로 %s %s 수량 %s" % (s, a["name"], num(a["qty"])))
    acc["holdings"] = res
    return log


def main():
    os.makedirs(DIR, exist_ok=True)
    if not os.path.exists(CFG):
        save_json(CFG, TEMPLATE)
        print("brokers.json 틀을 만들었어요 — 키를 넣어 주세요")
        return
    cfg = load_json(CFG, {})
    fetchers = [("kis", kis_fetch, ("appkey", "appsecret")), ("nh", nh_fetch, ("appkey", "appsecret")),
                ("toss", toss_fetch, ("client_id", "client_secret"))]
    result, notes, dry = {}, [], set()
    allow = cfg.get("apply_brokers")  # 있으면 여기 든 증권사만 실제로 반영(나머지는 미리보기만)
    for name, fn, need in fetchers:
        c = cfg.get(name) or {}
        if not all(c.get(k) for k in need):
            continue
        try:
            got = fn(c)
            result.update(got)
            if isinstance(allow, list) and name not in allow:
                dry.update(got.keys())
            notes.append("%s OK(%s)" % (name, ", ".join("%s %d종목" % (k, len(v)) for k, v in got.items())))
        except Exception as e:
            if "401" in str(e):
                drop_token(name)
            notes.append("%s 실패: %s" % (name, str(e)[:160]))
    print(" / ".join(notes) or "키가 들어간 증권사 없음")
    if PROBE or not result:
        return
    d = sb_get("__asset_port__")
    port = d.get("port") or {}
    accs = {a.get("name"): a for a in port.get("accounts") or []}
    before = json.dumps(port, ensure_ascii=False, sort_keys=True)
    lines = []
    for acc_name, items in result.items():
        acc = accs.get(acc_name)
        if acc is None:
            lines.append("[%s] 앱에 이런 계좌 이름이 없음 — brokers.json 의 계좌 이름 확인" % acc_name)
            continue
        old_n = sum(1 for h in acc.get("holdings") or [] if h.get("symbol"))
        if not items and old_n:
            lines.append("[%s] 증권사가 0종목을 돌려줌(앱 %d종목) — 안전을 위해 손대지 않음" % (acc_name, old_n))
            continue
        if acc_name in dry:
            acc = json.loads(json.dumps(acc))  # 사본에만 맞춰 본다 — 서버엔 안 씀
        lg = merge_account(acc, items)
        lines.append("[%s]%s %d종목 → %d종목" % (acc_name, " (미리보기만)" if acc_name in dry else "", old_n,
                                              sum(1 for h in acc["holdings"] if h.get("symbol"))))
        lines += lg
    changed = json.dumps(port, ensure_ascii=False, sort_keys=True) != before
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    open(PREVIEW, "w", encoding="utf-8").write(
        "%s · apply=%s · 바뀜=%s\n%s\n" % (stamp, cfg.get("apply"), changed, "\n".join(lines)))
    if not changed:
        print("바뀐 수량 없음")
        return
    if not cfg.get("apply"):
        print("확인 모드(apply=false) — 바뀔 내용만 holdings_preview.txt 에 남김")
        return
    os.makedirs(BACKUP, exist_ok=True)
    save_json(os.path.join(BACKUP, time.strftime("port_%Y%m%d_%H%M%S.json")), d)
    olds = sorted(os.listdir(BACKUP))
    for f in olds[:-60]:
        try:
            os.remove(os.path.join(BACKUP, f))
        except Exception:
            pass
    sb_put("__asset_port__", {"port": port, "baseV": d.get("baseV"), "at": now_iso()})
    print("서버 보유내역 고침(%d줄)" % len([l for l in lines if l.startswith("  ")]))


if __name__ == "__main__":
    main()
