#!/usr/bin/env python3
"""collect/rents.py 시험: 가짜 전월세 API로 실제 수집기를 돌린다. 실행: python collect/test_rents.py"""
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
KEY = "TEST+KEY"
DB = {}


def rent(name, umd, jibun, day, area, floor, dep, mon=0, ctype="신규", rr="", seq=None):
    d = {"aptNm": name, "umdNm": umd, "jibun": jibun, "buildYear": "2015", "dealDay": str(day), "excluUseAr": str(area), "floor": str(floor),
         "deposit": f"{dep:,}", "monthlyRent": str(mon), "contractType": ctype, "useRRRight": rr, "contractTerm": "26.10~28.10"}
    if seq:
        d["aptSeq"] = seq
    return d


class Api(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
        lawd, ym, page, rows = q.get("LAWD_CD"), q.get("DEAL_YMD"), int(q.get("pageNo", 1)), int(q.get("numOfRows", 10))
        allrows = DB.get((lawd, ym), [])
        part = allrows[(page - 1) * rows: page * rows]
        items = "".join("<item>" + "".join(f"<{k}>{escape(v)}</{k}>" for k, v in dict(t, sggCd=lawd, dealYear=ym[:4], dealMonth=str(int(ym[4:]))).items()) + "</item>" for t in part)
        body = f"<response><header><resultCode>000</resultCode><resultMsg>OK</resultMsg></header><body><items>{items}</items><totalCount>{len(allrows)}</totalCount></body></response>".encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    regions = json.loads((HERE / "regions.json").read_text(encoding="utf-8"))
    r = next(x for x in regions if x["lawd"] == "11680")             # 강남구
    geo = r["geo"]
    DB[("11680", "202612")] = [rent("은마", "대치동", "316", 3, 84.43, 5, 75000), rent("은마", "대치동", "316", 9, 84.43, 9, 80000, ctype="갱신", rr="사용"),
                               rent("은마", "대치동", "316", 12, 84.43, 3, 30000, mon=150), rent("새단지", "개포동", "12", 5, 59.9, 4, 60000, seq="11680-9999")]
    DB[("11680", "202611")] = [rent("은마아파트", "대치동", "316", 20, 76.79, 7, 70000)] + [rent("은마", "대치동", "316", d, 84.43, 2, 78000) for d in range(1, 4)]
    fails = []
    with tempfile.TemporaryDirectory() as td:
        data = Path(td)
        (data / "apt").mkdir()
        (data / "apt" / f"{geo}.json").write_text(json.dumps({"v": 1, "geo": geo, "years": [2026], "apts": [
            {"id": "11680-300", "n": "은마", "u": "대치동", "j": "316", "y": 1979, "c": 100, "t": [[76, 1, 20261201, 200000, 3, 200000, 20261201, 1, 0]]}]}, ensure_ascii=False), encoding="utf-8")
        e = dict(os.environ, RENT_API_URL=f"http://127.0.0.1:{srv.server_port}/rent", RENT_DATA_DIR=str(data), TR_TODAY="2026-12-21T09:00", RENT_MONTHS="3",
                 TR_WAITS="0,0", TR_ROWS="2", DATA_GO_KR_KEY=KEY, RENT_CALLS="5000")
        p = subprocess.run([sys.executable, str(HERE / "rents.py")], env=e, capture_output=True, text=True, timeout=300)
        out = p.stdout + p.stderr
        if p.returncode:
            print(out)
            sys.exit(1)
        f = json.loads((data / "rent" / f"{geo}.json").read_text(encoding="utf-8"))
        keys = [a[0] for a in f["apts"]]
        if "11680-300" not in keys:
            fails.append(f"같은 동·지번 매매 단지로 잇기 {keys}")
        if "11680-9999" not in keys:
            fails.append("aptSeq 가 있으면 그대로")
        if len(f["rows"]) != 8:
            fails.append(f"계약 줄 수 {len(f['rows'])} (쪽 나눔 포함 8)")
        A = json.loads((data / "rent_apt" / f"{geo}.json").read_text(encoding="utf-8"))["apts"]
        t84 = next(t for t in A["11680-300"] if t[0] == 84)
        if t84[1] != 5 or t84[2] != 78000 or t84[5] != 1 or t84[6] != 30000 or t84[7] != 150:
            fails.append(f"84㎡ 요약 {t84}")
        if not any(r[6] == 3 for r in f["rows"]):
            fails.append("갱신·갱신요구권 표시")
        st = json.loads((data / "rent_stats.json").read_text(encoding="utf-8"))
        if st["months"] != ["202610", "202611", "202612"] or st["geo"][geo][1][0] != 4:
            fails.append(f"구역 통계 {st['months']} {st['geo'].get(geo)}")
        meta = json.loads((data / "rent_meta.json").read_text(encoding="utf-8"))
        if meta["monthsDone"] != 3:
            fails.append(f"받은 달 {meta}")
        if "전월세 응답 열" not in out:
            fails.append("응답 열 기록")
        # 다시 돌려도 같은 결과(최근 달을 다시 받아 바꿔 끼운다)
        p2 = subprocess.run([sys.executable, str(HERE / "rents.py")], env=e, capture_output=True, text=True, timeout=300)
        f2 = json.loads((data / "rent" / f"{geo}.json").read_text(encoding="utf-8"))
        if len(f2["rows"]) != 8:
            fails.append(f"다시 돌린 뒤 줄 수 {len(f2['rows'])}")
    if fails:
        print("전월세 시험 실패:\n - " + "\n - ".join(fails))
        sys.exit(1)
    print("전월세 시험 통과")


if __name__ == "__main__":
    main()
