"""부동산원 다시 받기 시험: 성공·계속 무응답(하루/이틀)·인증키 오류에서 알림이 맞게 나오는지."""
import json, os, subprocess, sys, tempfile, threading
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
MODE = ["down"]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if MODE[0] == "down":
            self.send_response(503)
            self.end_headers()
            return
        if MODE[0] == "key":
            body = {"RESULT": {"CODE": "ERROR-290", "MESSAGE": "인증키가 유효하지 않습니다."}}
        elif "SttsApiTblItm" in self.path:
            body = {"SttsApiTblItm": [{"head": [{"list_total_count": 1}]}, {"row": [{"ITM_TAG": "분류", "ITM_ID": 1, "ITM_FULLNM": "전국"}]}]}
        else:
            body = {"SttsApiTblData": [{"head": [{"list_total_count": 1}]}, {"row": [
                {"WRTTIME_IDTFR_ID": "202652", "WRTTIME_DESC": "2026-12-21", "CLS_ID": 1, "CLS_FULLNM": "전국", "ITM_NM": "지수", "DTA_VAL": 100}]}]}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()


def go(mode, age, script="rone_again.py", *args):
    MODE[0] = mode
    d = tempfile.mkdtemp()
    out = os.path.join(d, "out")
    open(out, "w").close()
    if age is not None:
        t = (datetime.now(timezone.utc) - timedelta(hours=age)).isoformat(timespec="seconds")
        json.dump({"asof": t}, open(os.path.join(d, "rone.json"), "w"))
    e = dict(os.environ, RONE_API_URL="http://127.0.0.1:%d/SttsApiTblData.do" % srv.server_port, RONE_DATA_DIR=d, RONE_API_KEY="k",
             GEO_JSON=os.path.join(HERE, "..", "geo.json"), AGAIN_WAITS="0", RONE_WAITS="0,0", GITHUB_OUTPUT=out)
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *args], env=e, capture_output=True, text=True)
    return r, open(out, encoding="utf-8").read()


r, o = go("down", 14, "rone.py")
assert r.returncode == 1 and "noresp=1" in o and "::warning::" in r.stderr, (r, o)
r, o = go("key", 14, "rone.py")
assert r.returncode == 1 and "noresp" not in o and "::error::" in r.stderr, (r, o)
r, o = go("ok", 14, "rone_again.py", "rone")
assert r.returncode == 0 and o == "alert=\n", (r, o)
r, o = go("down", 14, "rone_again.py", "rone")
assert r.returncode == 0 and o == "alert=\n" and "::warning::" in r.stdout, (r, o)
r, o = go("down", 38, "rone_again.py", "rone")
assert "주간 시세 부동산원 응답 없음" in o, (r, o)
r, o = go("down", None, "rone_again.py", "rone")
assert "받은 적 없음" in o, (r, o)
r, o = go("key", 14, "rone_again.py", "rone")
assert "주간 시세 수집 오류" in o, (r, o)
r, o = go("down", None, "rone_again.py", "demand")
assert o == "alert=\n", (r, o)
r, o = go("down", None, "rone_again.py")
assert o == "alert=\n" and "뒤 다시" not in r.stdout, (r, o)
print("부동산원 다시 받기 시험 통과")
