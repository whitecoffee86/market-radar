"""금리 수집 시험: 가짜 ECOS 로 월별·일별 받기, 틀린 키, 빈 자료."""
import json, os, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
seen = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        p = self.path.split("/")      # /StatisticSearch/KEY/json/kr/1/10000/TABLE/CYCLE/START/END/ITEM
        seen.append(p)
        key, table, cyc, start, end, item = p[2], p[7], p[8], p[9], p[10], p[11]
        if key != "k":
            body = {"RESULT": {"CODE": "INFO-100", "MESSAGE": "인증키가 유효하지 않습니다."}}
        elif item == "BECBLA03041":
            body = {"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}}
        elif cyc == "M":
            rows = [{"TIME": "2026%02d" % i, "DATA_VALUE": "%.2f" % (2 + i / 100)} for i in range(1, 11)]
            if item == "0101000":
                rows.append({"TIME": "202611", "DATA_VALUE": "2.5"})
            body = {"StatisticSearch": {"list_total_count": len(rows), "row": rows}}
        else:
            rows = [{"TIME": "202612%02d" % i, "DATA_VALUE": "3.%d" % i} for i in (10, 11, 14)]
            body = {"StatisticSearch": {"list_total_count": len(rows), "row": rows}}
        b = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b)


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp()


def run(key="k"):
    e = dict(os.environ, ECOS_API_URL="http://127.0.0.1:%d" % srv.server_port, RATES_DATA_DIR=tmp, ECOS_API_KEY=key, RATES_TODAY="20261218")
    return subprocess.run([sys.executable, "-I", os.path.join(HERE, "rates.py")], env=e, capture_output=True, text=True)


r = run("")
assert r.returncode != 0 and "ECOS_API_KEY" in r.stdout + r.stderr
r = run("bad")
assert r.returncode != 0 and "INFO-100" in r.stdout + r.stderr and "bad" not in r.stdout + r.stderr, r.stdout + r.stderr
seen.clear()
r = run()
assert r.returncode == 0, r.stdout + r.stderr
d = json.load(open(os.path.join(tmp, "rates.json"), encoding="utf-8"))
assert d["months"][0] == "202601" and d["months"][-1] == "202611", d["months"]
assert d["m"]["base"][-1] == 2.5 and d["m"]["mort"][-1] is None and d["m"]["mort"][9] == 2.1, d["m"]["mort"]
assert d["m"]["jeonse"] == [None] * 11                     # 자료 없음은 비워 둔다
assert d["days"] == ["20261210", "20261211", "20261214"] and d["d"]["ktb3"][-1] == 3.14
assert d["names"]["group"] == "집단대출"
assert any(p[8] == "M" and p[9] == "201501" and p[10] == "202612" for p in seen)
assert any(p[8] == "D" and p[9] == "20260601" and p[10] == "20261218" for p in seen), [p[8:11] for p in seen if p[8] == "D"]
print("금리 시험 통과 · 월별", len(d["m"]), "계열")
