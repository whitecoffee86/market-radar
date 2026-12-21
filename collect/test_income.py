import json, os, sys, threading, http.server, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
rows = []
def add(c1, nm, c2, itm, unit, yr, v):
    rows.append({"C1": c1, "C1_NM": nm, "C2": c2, "ITM_NM": itm, "UNIT_NM": unit, "PRD_DE": yr, "DT": str(v)})
for yr in ("2023", "2024"):
    for c1, nm, n, amt in [("A00", "전국", 20000000, 900000000), ("A01", "서울", 5000000, 250000000), ("A0101", "강남구", 300000, 27000000),
                           ("A03", "경기", 6000000, 260000000), ("A0302", "고양시", 400000, 17000000), ("A0331", "화성시", 500000, 26000000),
                           ("A04", "광주", 600000, 24000000), ("A0401", "동구", 40000, 1500000), ("A18", "기타", 1, 1)]:
        for c2 in ("B01", "B02"):
            add(c1, nm, c2, "인원", "명", yr, n)
            add(c1, nm, c2, "금액", "백만원", yr, amt if c2 == "B02" else amt * 1.1)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = json.dumps(rows, ensure_ascii=False).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ.update(KOSIS_API_KEY="x", KOSIS_URL=f"http://127.0.0.1:{srv.server_port}/k", INCOME_OUT="/tmp/inc_t.json")
import income
income.OUT = __import__("pathlib").Path("/tmp/inc_t.json"); income.URL = os.environ["KOSIS_URL"]
if os.path.exists("/tmp/inc_t.json"): os.remove("/tmp/inc_t.json")
income.main()
d = json.load(open("/tmp/inc_t.json"))["home"]
r = d["r"]
print(d["years"], {k: v for k, v in r.items()})
assert r["00"][0] == [4500, 4500] and r["11230"][0][-1] == 9000
assert r["31101"][0][-1] == 4250 and r["31104"][0][-1] == 4250 and r["31240"][0][-1] == 5200
assert r["24010"][0][-1] == 3750 and r["11"][0][-1] == 5000
print("소득 시험 통과")
