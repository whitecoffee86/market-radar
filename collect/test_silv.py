#!/usr/bin/env python3
"""collect/silv.py 시험: 가짜 분양권 API + 청약 단지 하나로 웃돈 셈을 확인한다. 실행: python collect/test_silv.py"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
DB = {}


def deal(name, day, area, amt, kind="분", cancel=""):
    return {"aptNm": name, "umdNm": "잠원동", "jibun": "60-3", "dealDay": str(day), "excluUseAr": str(area), "floor": "10",
            "dealAmount": f"{amt:,}", "ownershipGbn": kind, "cdealType": cancel}


class Api(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
        allrows = DB.get((q.get("LAWD_CD"), q.get("DEAL_YMD")), [])
        page, rows = int(q.get("pageNo", 1)), int(q.get("numOfRows", 10))
        items = "".join("<item>" + "".join(f"<{k}>{escape(v)}</{k}>" for k, v in dict(t, dealYear=q["DEAL_YMD"][:4], dealMonth=str(int(q["DEAL_YMD"][4:]))).items()) + "</item>"
                        for t in allrows[(page - 1) * rows: page * rows])
        body = f"<response><header><resultCode>000</resultCode></header><body><items>{items}</items><totalCount>{len(allrows)}</totalCount></body></response>".encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    regions = json.loads((HERE / "regions.json").read_text(encoding="utf-8"))
    geo = next(x for x in regions if x["lawd"] == "11650")["geo"]
    DB[("11650", "202612")] = [deal("메이플자이", 3, 84.98, 300000), deal("메이플자이", 8, 84.98, 320000), deal("메이플자이", 9, 84.98, 900000, cancel="O"),
                               deal("메이플자이", 10, 84.98, 250000, kind="입"), deal("다른단지", 2, 59, 90000)]
    DB[("11650", "202611")] = [deal("메이플자이", 20, 59.95, 210000)]
    fails = []
    with tempfile.TemporaryDirectory() as td:
        data = Path(td)
        (data / "cheongyak_full.json").write_text(json.dumps({"apt": [{"id": "C1", "name": "메이플자이", "geo": geo, "notice": "2024-01-26",
                                                                         "types": [{"ar": 84.9846, "price": 172000}, {"ar": 59.9539, "price": 128000}]}]}, ensure_ascii=False), encoding="utf-8")
        e = dict(os.environ, SILV_API_URL=f"http://127.0.0.1:{srv.server_port}/s", SILV_DATA_DIR=str(data), TR_TODAY="2026-12-21T09:00", SILV_MONTHS="3",
                 TR_WAITS="0,0", TR_ROWS="2", DATA_GO_KR_KEY="K")
        p = subprocess.run([sys.executable, str(HERE / "silv.py")], env=e, capture_output=True, text=True, timeout=300)
        if p.returncode:
            print(p.stdout + p.stderr)
            sys.exit(1)
        s = json.loads((data / "silv_sum.json").read_text(encoding="utf-8"))
        c = s["cy"].get("C1")
        if not c:
            fails.append(f"청약 단지와 잇기 {s['cy']}")
        else:
            t84 = next(t for t in c["t"] if t[0] == 84)
            if t84[1] != 172000 or t84[2] != 3 or t84[3] != 310000 or t84[4] != 138000 or t84[9] != 3:
                fails.append(f"84㎡ 웃돈 {t84}")
            t59 = next(t for t in c["t"] if t[0] == 59)
            if t59[4] != 82000:
                fails.append(f"59㎡ 웃돈 {t59}")
        if not s["top"].get(geo) or s["top"][geo][0][0] != "메이플자이":
            fails.append(f"구역 상위 {s['top'].get(geo)}")
        rows = json.loads((data / "silv.json").read_text(encoding="utf-8"))["rows"]
        if len(rows) != 6:
            fails.append(f"거래 줄 {len(rows)}")
        p2 = subprocess.run([sys.executable, str(HERE / "silv.py")], env=e, capture_output=True, text=True, timeout=300)
        if len(json.loads((data / "silv.json").read_text(encoding="utf-8"))["rows"]) != 6:
            fails.append("다시 돌린 뒤 줄 수")
    if fails:
        print("분양권 시험 실패:\n - " + "\n - ".join(fails))
        sys.exit(1)
    print("분양권 시험 통과")


if __name__ == "__main__":
    main()
