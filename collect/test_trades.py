#!/usr/bin/env python3
"""collect/trades.py 시험: 가짜 실거래 API를 띄워 놓고 실제 수집기를 돌려 본다.

실행: python collect/test_trades.py
"""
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
KEY = "TEST+KEY/=="
DB = {}            # (시군구 코드, 계약월) → 거래 목록
CUT = set()        # 이 (코드, 월)은 응답 없이 연결을 끊는다
LIMIT_AFTER = [0]  # 0이 아니면 이만큼 부른 뒤부터 하루 한도 오류
hits = [0]


def trade(seq, name, umd, day, area, floor, amount, cancel="", jibun="1", year=2010, direct=False):
    return {"aptSeq": seq, "aptNm": name, "umdNm": umd, "jibun": jibun, "buildYear": str(year), "dealDay": str(day), "excluUseAr": str(area),
            "floor": str(floor), "dealAmount": f"{amount:,}", "cdealType": cancel, "cdealDay": "26.12.01" if cancel else "",
            "dealingGbn": "직거래" if direct else "중개거래", "rgstDate": "", "roadNm": "시험로", "roadNmBonbun": "00012", "roadNmBubun": "00000"}


class Api(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
        hits[0] += 1
        lawd, ym, page, rows = q.get("LAWD_CD"), q.get("DEAL_YMD"), int(q.get("pageNo", 1)), int(q.get("numOfRows", 10))
        if (lawd, ym) in CUT:
            self.connection.close()
            return
        if q.get("serviceKey") != KEY:
            body = "<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg><returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg><returnReasonCode>30</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>"
        elif LIMIT_AFTER[0] and hits[0] > LIMIT_AFTER[0]:
            body = "<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg><returnAuthMsg>LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR</returnAuthMsg><returnReasonCode>22</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>"
        else:
            allrows = DB.get((lawd, ym), [])
            part = allrows[(page - 1) * rows: page * rows]
            items = "".join("<item>" + "".join(f"<{k}>{escape(v)}</{k}>" for k, v in dict(t, sggCd=lawd, dealYear=ym[:4], dealMonth=str(int(ym[4:]))).items()) + "</item>" for t in part)
            body = f"<response><header><resultCode>000</resultCode><resultMsg>OK</resultMsg></header><body><items>{items}</items><numOfRows>{rows}</numOfRows><pageNo>{page}</pageNo><totalCount>{len(allrows)}</totalCount></body></response>"
        raw = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/xml;charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def run(data, today, key=KEY, **env):
    e = dict(os.environ, TR_API_URL=f"http://127.0.0.1:{PORT}/trade", TR_DATA_DIR=str(data), TR_TODAY=today, TR_SINCE="2026-08",
             TR_WAITS="0,0", TR_ROWS="500", DATA_GO_KR_KEY=key)
    e.update({k: str(v) for k, v in env.items()})
    if not key:
        e.pop("DATA_GO_KR_KEY")
    hits[0] = 0
    p = subprocess.run([sys.executable, str(HERE / "trades.py")], env=e, capture_output=True, text=True, timeout=300)
    return p.returncode, p.stdout + p.stderr, hits[0]


def load(data, rel):
    return json.loads((data / rel).read_text(encoding="utf-8"))


def rows_of(data, geo, year=2026):
    f = load(data, f"trades/{geo}/{year}.json")
    return [(f["apts"][r[0]][0], r[1], r[2], r[3], r[4], r[5]) for r in f["rows"]]


def main():
    global PORT
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
    PORT = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    n_codes = len(json.loads((HERE / "regions.json").read_text(encoding="utf-8")))

    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp)
        # 1) 키 없음 → 아무것도 하지 않음
        rc, out, n = run(data, "2026-12-17T05:17", key="")
        assert rc == 0 and "건너뜁니다" in out and n == 0 and not any(data.iterdir()), out
        # 2) 틀린 키 → 실패로 끝나고 파일을 만들지 않음, 키는 출력에 없음
        rc, out, n = run(data, "2026-12-17T05:17", key="WRONG")
        assert rc != 0 and "키를 받지 않습니다" in out and "WRONG" not in out and not any(data.iterdir()), out

        # 3) 첫 실행: 호출 한도 때문에 최근 3개월만
        DB[("11680", "202610")] = [trade("11680-1", "강남시험", "역삼동", 5, 84.97, 10, 250000), trade("11680-1", "강남시험", "역삼동", 9, 84.97, 3, 240000),
                                   trade("11680-1", "강남시험", "역삼동", 20, 59.5, 7, 180000)]
        DB[("11680", "202611")] = [trade("11680-1", "강남시험", "역삼동", 2, 84.97, 15, 255000),
                                   trade("11680-1", "강남시험", "역삼동", 2, 84.97, 15, 255000)]          # 똑같은 거래 두 건(같은 층 두 집)
        DB[("41135", "202611")] = [trade(f"41135-{i % 7}", f"분당시험{i % 7}", "정자동", 1 + i % 28, 84.5, 1 + i % 20, 100000 + i) for i in range(1200)]   # 쪽 나눔
        DB[("41192", "202612")] = [trade("41192-5", "원미시험", "중동", 3, 59.9, 5, 60000)]
        DB[("41194", "202612")] = [trade("41194-9", "소사시험", "소사본동", 4, 84.9, 8, 70000)]
        DB[("28125", "202612")] = [trade("28125-1", "제물포시험", "송림동", 6, 59.0, 4, 30000), trade("28125-2", "신흥시험", "신흥동3가", 7, 84.0, 9, 40000)]
        DB[("11680", "202609")] = [trade("11680-1", "강남시험", "역삼동", 11, 84.97, 5, 230000)]
        rc, out, n = run(data, "2026-12-17T05:17", TR_CALLS=2 * n_codes + 2 + int(n_codes * 1.2) + 50)    # 세 달까지만 되는 한도
        assert rc == 0, out
        st = load(data, "trades_state.json")
        assert sorted(st["months"]) == ["202610", "202611", "202612"], st["months"].keys()
        assert n == 3 * n_codes + 2, (n, n_codes)                       # 분당 1,200건은 500건씩 3쪽
        g = rows_of(data, "11230")
        assert len(g) == 5 and sum(1 for r in g if r[1] == 1102) == 2, g
        assert len(rows_of(data, "31023")) == 1200
        assert {r[0] for r in rows_of(data, "31050")} == {"41192-5", "41194-9"}          # 부천 3개 구 → 지도의 부천시
        assert [r[0] for r in rows_of(data, "23020")] == ["28125-1"] and [r[0] for r in rows_of(data, "23010")] == ["28125-2"]   # 제물포구 → 옛 동구·중구
        apt = load(data, "apt/11230.json")["apts"][0]
        t84 = next(t for t in apt["t"] if t[0] == 84)
        assert apt["n"] == "강남시험" and apt["r"] == "시험로 12" and t84[1] == 4 and t84[3] == 255000 and t84[5] == 255000 and t84[8] == 1, apt
        rec = load(data, "trades_recent.json")
        assert rec["new"] == [] and any(h[2] == "11680-1" and h[8] == 255000 and h[9] == 250000 for h in rec["high"]), rec
        meta = load(data, "trades_meta.json")
        assert meta["from"] == "202610" and meta["monthsDone"] == 3 and meta["monthsAll"] == 5 and meta["trades"] == 1209, meta
        stats = load(data, "trade_stats.json")
        assert stats["months"][-1] == "202612" and stats["geo"]["11230"][-2][0] == 2, stats["geo"]["11230"]

        # 4) 다음 날: 새 거래 1건(최고가), 해제 1건. 남은 달도 채움
        DB[("11680", "202611")].append(trade("11680-1", "강남시험", "역삼동", 28, 84.97, 20, 270000))
        DB[("11680", "202610")][1] = trade("11680-1", "강남시험", "역삼동", 9, 84.97, 3, 240000, cancel="O")
        rc, out, n = run(data, "2026-12-18T05:17")
        assert rc == 0, out
        st = load(data, "trades_state.json")
        assert len(st["months"]) == 5 and st["log"][-1]["new"] == 1, st["log"][-1]
        rec = load(data, "trades_recent.json")
        assert len(rec["new"]) == 1 and rec["new"][0][0] == "2026-12-18" and rec["new"][0][9] == 270000 and rec["new"][0][10] == 1, rec["new"]
        assert rec["newCount"]["2026-12-18"] == 1
        g = rows_of(data, "11230")
        assert len(g) == 7 and sum(1 for r in g if r[5] & 1) == 1, g
        t84 = next(t for t in load(data, "apt/11230.json")["apts"][0]["t"] if t[0] == 84)
        assert t84[1] == 5 and t84[3] == 270000, t84                    # 해제된 거래는 건수·가격에서 빠진다
        assert load(data, "trades_meta.json")["from"] == "202608"

        # 5) 같은 날 한 번 더(채우기 전용): 채울 달이 없으면 부르지 않고 끝. 아침에 찾은 새 거래는 그대로
        rc, out, n = run(data, "2026-12-18T11:17", TR_MODE="backfill")
        assert rc == 0 and n == 0 and "채울 달이 없습니다" in out, out
        assert len(load(data, "trades_recent.json")["new"]) == 1

        # 6) 한 코드가 계속 끊김 → 그 구역의 그 달은 그대로 두고 표시, 다음에 다시 받음
        CUT.add(("41192", "202612"))
        DB[("41194", "202612")].append(trade("41194-9", "소사시험", "소사본동", 15, 84.9, 2, 71000))
        rc, out, n = run(data, "2026-12-19T05:17")
        assert rc == 0, out
        st = load(data, "trades_state.json")
        assert st["months"]["202612"].get("miss") == ["41192"], st["months"]["202612"]
        assert len(rows_of(data, "31050")) == 2                         # 부천은 건드리지 않음
        CUT.clear()
        rc, out, n = run(data, "2026-12-19T11:17", TR_MODE="backfill")
        assert rc == 0, out
        st = load(data, "trades_state.json")
        assert "miss" not in st["months"]["202612"] and len(rows_of(data, "31050")) == 3 and st["log"][-1]["new"] == 0, st["log"][-1]
        assert n == 3, n                                                # 부천 3개 구 코드만 다시 불렀다

        # 7) 하루 한도에 닿음 → 받은 달까지만 저장하고 정상 종료
        before = json.dumps(load(data, "trades_state.json")["months"], sort_keys=True)
        LIMIT_AFTER[0] = n_codes + 40
        DB[("11680", "202612")] = [trade("11680-1", "강남시험", "역삼동", 1, 84.97, 9, 280000)]
        DB[("11680", "202611")].append(trade("11680-1", "강남시험", "역삼동", 29, 84.97, 2, 262000))
        rc, out, n = run(data, "2026-12-20T05:17")
        LIMIT_AFTER[0] = 0
        assert rc == 0 and "하루 호출 한도" in out, out
        st = load(data, "trades_state.json")
        assert st["log"][-1]["stop"] == "limit" and st["log"][-1]["months"] == ["202612"], st["log"][-1]
        assert st["months"]["202611"]["at"].startswith("2026-12-19") and before != json.dumps(st["months"], sort_keys=True)
        assert sum(1 for r in rows_of(data, "11230") if r[4] == 262000) == 0     # 끊긴 달은 반영하지 않음

        # 8) 코드 표에 시군구가 새로 들어옴(전남광주 12xxx) → 받아 둔 달에 그 코드만 채워 넣고, 새로 신고된 거래로 세지 않음
        st = load(data, "trades_state.json")
        st.pop("codes")
        (data / "trades_state.json").write_text(json.dumps(st), encoding="utf-8")
        DB[("12210", "202609")] = [trade("29110-7", "광주시험", "계림동", 8, 84.9, 6, 50000)]
        rc, out, n = run(data, "2026-12-20T11:17", TR_MODE="backfill")
        assert rc == 0 and "새로 들어왔습니다" in out, out
        st = load(data, "trades_state.json")
        assert n == 27 * 5 and not any(d.get("miss") for d in st["months"].values()) and st["log"][-1]["new"] == 0, (n, st["months"], st["log"][-1])
        assert [r[0] for r in rows_of(data, "24010")] == ["29110-7"] and len(st["codes"]) == n_codes
        assert sum(1 for r in rows_of(data, "11230") if r[4] == 280000) == 1    # 다른 구역은 그대로

    print(f"실거래 시험 통과 · 시군구 코드 {n_codes}개")
    srv.shutdown()


if __name__ == "__main__":
    main()
