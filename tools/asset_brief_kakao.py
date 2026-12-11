# -*- coding: utf-8 -*-
"""자산앱 모닝 브리핑 — 카카오톡 「나와의 채팅」 200자 요약(2026-12-11(금) 이사님).

이 PC 에서만 돈다(카카오 로그인 값은 PC 의 %LOCALAPPDATA%\\asset_quotes\\kakao.json 에만 둔다 · 저장소·서버에 안 올림).
  python asset_brief_kakao.py login   : 처음 한 번 — 브라우저로 카카오 로그인·동의 → 값 저장 → 시험 메시지
  python asset_brief_kakao.py send    : 요약 보내기(하루 한 번 · 작업 스케줄러가 평일 08:10 에 부름)
  python asset_brief_kakao.py test    : 오늘 보냈어도 한 번 더 보내기
카카오 개발자 앱 「내자산」(ID 1689388) · 리다이렉트 http://localhost:8765 · 동의항목 talk_message
"""
import os, sys, json, time, getpass, datetime, webbrowser, urllib.request, urllib.parse, http.server, re

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asset_quotes_relay as R

DIR = os.path.join(os.environ.get("LOCALAPPDATA", "."), "asset_quotes")
CFG = os.path.join(DIR, "kakao.json")
LOG = os.path.join(DIR, "kakao_log.txt")
REDIRECT = "http://localhost:8765"
APP_URL = "https://sunghun-kang.github.io/golf-journal/portfolio-web/"
KST = datetime.timezone(datetime.timedelta(hours=9))
WD = "월화수목금토일"


def log(msg):
    os.makedirs(DIR, exist_ok=True)
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        old = open(LOG, encoding="utf-8").read().splitlines()
    except Exception:
        old = []
    open(LOG, "w", encoding="utf-8").write("\n".join((old + [line])[-200:]) + "\n")
    try:
        print(line)
    except Exception:
        pass


def load():
    try:
        return json.load(open(CFG, encoding="utf-8"))
    except Exception:
        return {}


def save(c):
    os.makedirs(DIR, exist_ok=True)
    json.dump(c, open(CFG, "w", encoding="utf-8"))


def post(url, data, token=None):
    h = {"Content-Type": "application/x-www-form-urlencoded;charset=utf-8"}
    if token:
        h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError("HTTP %s %s" % (e.code, e.read().decode("utf-8", "replace")[:300]))


def token_req(c, extra):
    d = {"client_id": c["rest_key"], **extra}
    if c.get("secret"):
        d["client_secret"] = c["secret"]
    return post("https://kauth.kakao.com/oauth/token", d)


def login():
    c = load()
    if not c.get("rest_key"):
        c["rest_key"] = input("REST API 키(플랫폼 키 화면의 Default Rest API Key): ").strip()
    input("클라이언트 시크릿 코드를 복사(Ctrl+C)해 둔 다음 여기서 Enter (시크릿을 안 쓰면 아무것도 복사하지 말고 Enter): ")
    s = ""
    try:                                      # 26-12-11: 숨김 입력 칸에 붙여넣기가 안 돼서 클립보드에서 바로 읽음
        import tkinter
        tk = tkinter.Tk(); tk.withdraw()
        s = (tk.clipboard_get() or "").strip()
        tk.clipboard_clear(); tk.update(); tk.destroy()   # 읽고 나서 클립보드 비움
    except Exception:
        s = ""
    if not re.fullmatch(r"[A-Za-z0-9]{20,64}", s) or s == c["rest_key"]:
        if s == c["rest_key"]:
            print("복사된 것은 REST API 키예요 — 클라이언트 시크릿이 아님")
        s = ""
    c["secret"] = s
    print("받은 시크릿 글자 수: %d (보통 32자 · 0이면 붙여넣기가 안 된 것)" % len(s))
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>카카오 연결 %s — 이 창은 닫아도 됩니다</h2>".encode() % ("완료" if "code" in got else "실패").encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 8765), H)
    url = "https://kauth.kakao.com/oauth/authorize?" + urllib.parse.urlencode(
        {"client_id": c["rest_key"], "redirect_uri": REDIRECT, "response_type": "code", "scope": "talk_message"})
    print("브라우저에서 카카오 로그인 → 「카카오톡 메시지 전송」 동의를 눌러 주세요…")
    webbrowser.open(url)
    srv.timeout = 300
    while not got:
        srv.handle_request()
    if "code" not in got:
        print("로그인 실패:", got.get("error_description") or got.get("error"))
        sys.exit(1)
    t = token_req(c, {"grant_type": "authorization_code", "redirect_uri": REDIRECT, "code": got["code"]})
    c.update(access=t["access_token"], refresh=t["refresh_token"],
             exp=time.time() + t.get("expires_in", 0) - 120,
             refresh_exp=time.time() + t.get("refresh_token_expires_in", 0))
    save(c)
    log("로그인 완료 · 로그인 값 저장(이 PC 에만) · 다시 로그인 필요한 날 %s" % time.strftime("%Y-%m-%d", time.localtime(c["refresh_exp"])))
    send_text(c, "[내 자산] 카카오톡 연결 완료 ✅\n평일 아침 8시쯤 시황 요약을 여기로 보내 드려요.")
    print("카톡 「나와의 채팅」에 시험 메시지를 보냈어요.")


def access(c):
    if time.time() < c.get("exp", 0):
        return c["access"]
    t = token_req(c, {"grant_type": "refresh_token", "refresh_token": c["refresh"]})
    c["access"] = t["access_token"]
    c["exp"] = time.time() + t.get("expires_in", 0) - 120
    if t.get("refresh_token"):            # 남은 기간이 한 달 안쪽이면 카카오가 새로 줌
        c["refresh"] = t["refresh_token"]
        c["refresh_exp"] = time.time() + t.get("refresh_token_expires_in", 0)
    save(c)
    return c["access"]


def send_text(c, text):
    tmpl = {"object_type": "text", "text": text[:200],
            "link": {"web_url": APP_URL, "mobile_web_url": APP_URL}, "button_title": "앱 열기"}
    r = post("https://kapi.kakao.com/v2/api/talk/memo/default/send",
             {"template_object": json.dumps(tmpl, ensure_ascii=False)}, access(c))
    if r.get("result_code") != 0:
        raise RuntimeError("보내기 실패 %s" % r)


def short(n, k=10):
    n = re.sub(r"\s*\(.*?\)\s*", " ", str(n or "")).strip()
    return n if len(n) <= k else n[:k] + "…"


def summary(now):
    def get(i):
        rows = R.http_json(R.SB_URL + "/rest/v1/golf_posts?id=eq." + i + "&select=data", R.sb_headers())
        return (rows and rows[0] and rows[0]["data"]) or {}
    qd, nd = get(R.ROW_ID), get(R.NEWS_ID)
    names = nd.get("names") or {}
    items = [(s, names.get(s, s), q.get("changePct") or 0) for s, q in (qd.get("quotes") or {}).items() if q.get("price")]
    items.sort(key=lambda x: -x[2])
    up, dn = [i for i in items if i[2] > 0], [i for i in items if i[2] < 0][::-1]
    f = lambda arr, n: ", ".join("%s %+.1f%%" % (short(i[1]), i[2]) for i in arr[:n])
    head = "[오늘의 시황 %s(%s)] 오름 %d·내림 %d. " % (now.strftime("%m-%d"), WD[now.weekday()], len(up), len(dn))
    body = ("▲" + f(up, 3) + ". " if up else "") + ("▼" + f(dn, 3) + ". " if dn else "")
    nowms = now.timestamp() * 1000
    news = nd.get("news") or {}
    issue = ""
    for s, n, p in sorted(items, key=lambda x: -abs(x[2])):
        a = [x for x in (news.get(s) or []) if nowms - x["t"] < 24 * 3600 * 1000]
        if a:
            issue = "이슈: %s — %s" % (short(n), a[0]["title"])
            break
    tail = " 상세는 Gmail 브리핑."
    room = 200 - len(head) - len(body) - len(tail)
    if room < 10:
        body = ("▲" + f(up, 2) + ". " if up else "") + ("▼" + f(dn, 2) + ". " if dn else "")
        room = 200 - len(head) - len(body) - len(tail)
    if len(issue) > room:
        issue = issue[:max(0, room - 1)] + "…" if room > 12 else ""
    return (head + body + issue + tail)[:200]


def send(force=False):
    c = load()
    if not c.get("refresh"):
        log("카카오 로그인 값 없음 — 「login」 먼저")
        sys.exit(1)
    now = datetime.datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    if now.weekday() >= 5 and not force:
        return
    if c.get("sent") == today and not force:
        log("오늘은 이미 보냄")
        return
    try:
        R.main()                          # 시세·뉴스 새로 받기(실패해도 지난 값으로)
    except BaseException as e:
        log("시세 새로 받기 실패 %r" % e)
    text = summary(now)
    if c.get("refresh_exp", 0) - time.time() < 7 * 86400:
        text = (text[:150] + "… ⚠카톡 연결이 곧 끊겨요: PC 에서 다시 로그인")[:200]
    send_text(c, text)
    c["sent"] = today
    save(c)
    log("보냄 %d자" % len(text))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "send"
    try:
        if cmd == "login":
            login()
        else:
            send(force=(cmd == "test"))
    except SystemExit:
        raise
    except Exception as e:
        log("실패 %s" % e)
        sys.exit(1)
