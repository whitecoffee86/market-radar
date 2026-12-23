#!/usr/bin/env python3
"""수집 코드를 가짜 API로 돌려 보는 시험.  실행: python collect/test_cheongyak.py

실제 API 규격서(api.odcloud.kr)의 항목 이름으로 만든 가짜 응답을 쓰고, 숫자가 맞게 계산되는지 확인한다.
"""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
TODAY = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()


def d(days):
    return (TODAY + dt.timedelta(days=days)).isoformat()


def detail(no, name, builder, bgn, end, notice, kind="민영"):
    return {"HOUSE_MANAGE_NO": no, "PBLANC_NO": no, "HOUSE_NM": name, "HOUSE_SECD_NM": "APT",
            "HOUSE_DTL_SECD_NM": kind, "RENT_SECD_NM": "분양주택", "SUBSCRPT_AREA_CODE_NM": "경기",
            "HSSPLY_ZIP": "12345", "HSSPLY_ADRES": "경기도 시험시 시험동 1", "TOT_SUPLY_HSHLDCO": 300,
            "RCRIT_PBLANC_DE": notice, "RCEPT_BGNDE": bgn, "RCEPT_ENDDE": end, "PRZWNER_PRESNATN_DE": end,
            "CNTRCT_CNCLS_BGNDE": end, "CNTRCT_CNCLS_ENDDE": end, "MVN_PREARNGE_YM": "202903",
            "CNSTRCT_ENTRPS_NM": builder, "BSNS_MBY_NM": "시험조합", "PARCPRC_ULS_AT": "N",
            "IMPRMN_BSNS_AT": "Y", "PBLANC_URL": "https://example.invalid/" + no}


DETAILS = [
    detail("A1", "시험자이 더 퍼스트", "지에스건설(주)", d(-33), d(-30), d(-45)),
    detail("B2", "시험 아이파크자이", "에이치디씨현대산업개발(주), 지에스건설(주)", d(-103), d(-100), d(-115)),
    detail("C3", "시험 호반써밋", "(주)호반건설", d(5), d(8), d(-3)),
    detail("D4", "시험 힐스테이트", "현대건설(주)", d(-13), d(-10), d(-25)),
    detail("E5", "시험 푸르지오", "(주)대우건설", d(-63), d(-60), d(-75)),
    detail("F6", "시험지구 A-1블록 공공분양", "(주)한양", d(-83), d(-80), d(-95), kind="국민"),
    detail("G7", "시험자이 리버(조합원 취소분)", "지에스건설(주)", d(-93), d(-90), d(-99)),
]
# 자이르네는 자회사(자이S&D) 단지 — 시공사에 GS건설이 같이 적혀 있어도 GS건설 분양으로 세지 않고 컨소로도 보지 않는다
sys.path.insert(0, str(HERE))
import cheongyak as _cy  # noqa: E402

_r = _cy.base_record(detail("Z9", "시험역자이르네", "자이에스앤디(주), 지에스건설(주)", d(-3), d(-1), d(-9)))
assert _r["top10"] == [] and _r["consortium"] is False, _r
_r = _cy.base_record(detail("Z8", "시험역 자이", "자이에스앤디(주), 지에스건설(주)", d(-3), d(-1), d(-9)))
assert _r["top10"] == ["GS건설"] and _r["consortium"] is True, _r

MDL = {
    "A1": [("059.9900A", 100, 80, "65,000"), ("084.9500A", 100, 20, "89,000")],
    "B2": [("084.9700A", 150, 50, "70,000"), ("114.8800", 80, 20, "98,000")],
    "C3": [("084.9100A", 200, 100, "60,000")],
    "D4": [("084.9300A", 250, 50, "75,000")],
    "E5": [("074.5000", 200, 100, "55,000")],
    "F6": [("059.5000", 300, 200, "40,000")],
    "G7": [("084.1000", 4, 0, "80,000")],
}
#            주택형, 순위, 거주코드, 공급, 접수, 경쟁률
CMPET = {
    "A1": [("059.9900A", 1, "01", 100, "1,200", "12.00"), ("059.9900A", 1, "02", 100, "300", "15.00"),
           ("084.9500A", 1, "01", 100, "2,500", "25.00"), ("084.9500A", 1, "02", 100, "500", "30.00")],
    "B2": [("084.9700A", 1, "01", 150, "180", "1.20"), ("084.9700A", 2, "01", 150, "0", "-"),
           ("114.8800", 1, "01", 80, "20", "(△60)"), ("114.8800", 2, "01", 80, "15", "(△45)")],
    "D4": [],
    "E5": [("074.5000", 1, "01", 200, "400", "2.00")],
    "F6": [],
    "G7": [("084.1000", 1, "01", 4, "2,000", "500.00")],
}


class H(BaseHTTPRequestHandler):
    hits = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        op = u.path.rsplit("/", 1)[-1]
        if q.get("page", "1") == "1":
            H.hits.append(op)          # 단지 한 곳당 한 번으로 센다(둘째 쪽부터는 세지 않음)
        if q.get("serviceKey") != "TEST+KEY/==":
            self.send_response(401); self.end_headers(); return
        no = q.get("cond[HOUSE_MANAGE_NO::EQ]")
        ids = [no] if no else list(MDL)          # 조건 없이 물으면 표 전체
        if op == "getAPTLttotPblancDetail":
            assert q["cond[RCRIT_PBLANC_DE::GTE]"] == "2024-01-01", q
            rows = DETAILS
        elif op == "getAPTLttotPblancMdl":
            rows = [{"HOUSE_MANAGE_NO": n, "MODEL_NO": str(i), "HOUSE_TY": t, "SUPLY_AR": "112.5", "SUPLY_HSHLDCO": g,
                     "SPSPLY_HSHLDCO": s, "LTTOT_TOP_AMOUNT": p} for n in ids for i, (t, g, s, p) in enumerate(MDL[n])]
        elif op == "getAPTLttotPblancCmpet":
            rows = [{"HOUSE_MANAGE_NO": n, "HOUSE_TY": t, "SUBSCRPT_RANK_CODE": r, "RESIDE_SECD": rs,
                     "RESIDE_SENM": "해당지역" if rs == "01" else "기타지역", "SUPLY_HSHLDCO": u_,
                     "REQ_CNT": rq, "CMPET_RATE": cr} for n in ids for (t, r, rs, u_, rq, cr) in CMPET.get(n, [])]
        elif op == "getAptLttotPblancScore":
            rows = [{"HOUSE_MANAGE_NO": "A1", "HOUSE_TY": "084.9500A", "RESIDE_SECD": "01", "LWET_SCORE": "62",
                     "TOP_SCORE": "74", "AVRG_SCORE": "66.5"}] if "A1" in ids else []
        elif op == "getAPTSpsplyReqstStus":
            rows = [{"HOUSE_MANAGE_NO": "A1", "HOUSE_TY": "084.9500A", "SPSPLY_HSHLDCO": 20, "CRSPAREA_MNYCH_CNT": 30,
                     "ETC_AREA_NWWDS_NMTW_CNT": 50, "SUBSCRPT_RESULT_NM": "청약접수 종료"}] if "A1" in ids else []
        elif op == "getRemndrLttotPblancDetail":
            rows = [{"HOUSE_MANAGE_NO": "R9", "HOUSE_NM": "시험 아이파크자이(무순위 2차)", "HOUSE_SECD_NM": "무순위",
                     "SUBSCRPT_AREA_CODE_NM": "경기", "TOT_SUPLY_HSHLDCO": 40, "RCRIT_PBLANC_DE": d(-20)},
                    {"HOUSE_MANAGE_NO": "R8", "HOUSE_NM": "시험자이 더 퍼스트", "HOUSE_SECD_NM": "불법행위 재공급",
                     "SUBSCRPT_AREA_CODE_NM": "경기", "TOT_SUPLY_HSHLDCO": 1, "RCRIT_PBLANC_DE": d(-5)}]
        elif op == "getOPTLttotPblancDetail":
            assert q["cond[RCRIT_PBLANC_DE::GTE]"] == "20240101", q
            rows = [{"HOUSE_MANAGE_NO": "O7", "HOUSE_NM": "다른 단지 임의공급", "HOUSE_SECD_NM": "임의공급", "TOT_SUPLY_HSHLDCO": 5,
                     "RCRIT_PBLANC_DE": d(-9).replace("-", "")}]
        else:
            self.send_response(404); self.end_headers(); return
        per, page = int(q["perPage"]), int(q["page"])
        part = rows[(page - 1) * per: page * per]
        body = json.dumps({"page": page, "perPage": per, "totalCount": len(rows), "matchCount": len(rows),
                           "currentCount": len(part), "data": part}, ensure_ascii=False).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(body)


def run(env_extra, root):
    env = dict(os.environ, **env_extra)
    code = ("import sys, pathlib; sys.path.insert(0, %r); import cheongyak as c; "
            "c.OUT = pathlib.Path(%r) / 'cheongyak.json'; c.ROOT = pathlib.Path(%r); sys.exit(c.main())"
            % (str(HERE), root, root))
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}/api"
    with tempfile.TemporaryDirectory() as tmp:
        # 1) 키가 없으면 아무것도 하지 않는다
        r = run({"DATA_GO_KR_KEY": "", "CY_API_BASE": base}, tmp)
        assert r.returncode == 0 and "건너뜁니다" in r.stdout and not H.hits, r.stdout + r.stderr
        # 2) 틀린 키는 분명한 오류로 끝난다(키는 출력되지 않는다)
        r = run({"DATA_GO_KR_KEY": "WRONG", "CY_API_BASE": base}, tmp)
        assert r.returncode != 0 and "인증 거부" in r.stderr and "WRONG" not in r.stdout + r.stderr, r.stderr
        # 3) 첫 수집. Encoding 키로 넣어도, 한 쪽에 2건씩 나눠 받아도 된다
        H.hits.clear()
        r = run({"DATA_GO_KR_KEY": "TEST%2BKEY%2F%3D%3D", "CY_API_BASE": base, "CY_PER_PAGE": "2"}, tmp)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "TEST" not in r.stdout + r.stderr
        out = json.loads((Path(tmp) / "cheongyak_full.json").read_text(encoding="utf-8"))
        light = json.loads((Path(tmp) / "cheongyak.json").read_text(encoding="utf-8"))
        a = {x["id"]: x for x in out["apt"]}
        assert len(a) == 7, len(a)
        A, B, C, D, F, G = a["A1"], a["B2"], a["C3"], a["D4"], a["F6"], a["G7"]
        assert A["top10"] == ["GS건설"] and not A["consortium"] and not A["minor"]
        assert A["sum"]["gen"] == 200 and A["sum"]["r1"] == 4500 and A["sum"]["r1Rate"] == 22.5, A["sum"]
        assert A["sum"]["short"] == 0 and A["sum"]["shortUnits"] == 0 and A["sum"]["r1Closed"] == 2 and A["sum"]["p84"] == 89000
        assert A["sum"]["spUnits"] == 20 and A["sum"]["spReq"] == 80 and A["sum"]["scoreLow"] == 62
        assert A["sum"]["bands"]["s"]["r1"] == 1500 and A["sum"]["bands"]["m"]["r1"] == 3000
        assert [x["kind"] for x in A["re"]] == ["불법행위 재공급"]
        assert sorted(B["top10"]) == ["GS건설", "IPARK현대산업개발"] and B["consortium"]
        assert B["sum"]["gen"] == 230 and B["sum"]["r1"] == 200 and B["sum"]["r2"] == 15
        assert B["sum"]["short"] == 1 and B["sum"]["shortUnits"] == 45 and B["sum"]["r1Closed"] == 1   # 114㎡: 공급 80, 1·2순위 35 and B["sum"]["bands"]["l"]["units"] == 80
        assert B["re"] == [{"kind": "무순위", "notice": d(-20), "units": 40, "id": "R9"}], B["re"]
        assert C["status"] == "pending" and C["cmpet"] == [] and C["top10"] == []
        assert D["status"] == "empty" and D["top10"] == ["현대건설"]          # 민영인데 비어 있음
        assert F["status"] == "na"                                            # 청약홈에서 접수하지 않은 공공분양
        assert G["minor"] and G["status"] == "ok" and G["sum"]["r1Rate"] == 500.0
        assert [n["apt"] for n in out["renotice"]] == ["B2", "A1", None]
        assert out["renotice"][2]["notice"] == d(-9)
        t = {b["name"]: b for b in out["builders"]}
        assert t["GS건설"]["sites"] == 2 and t["GS건설"]["consortium"] == 1 and "renotice" not in t["GS건설"]   # 취소분(G7)은 뺀다
        assert t["GS건설"]["shortUnits"] == 45 and t["GS건설"]["shortRate"] == 10.47, t["GS건설"]
        assert t["GS건설"]["gen"] == 430 and t["GS건설"]["r1"] == 4700 and t["GS건설"]["r1Rate"] == 10.93
        assert t["현대건설"]["sites"] == 0 and t["대우건설"]["sites"] == 1
        # 화면용 파일: 순위별 경쟁률은 빼고 요약만. 숫자는 전체 파일과 같다
        assert all("cmpet" not in x and "sum" in x and "types" in x for x in light["apt"])
        assert {x["id"]: x["sum"] for x in light["apt"]} == {x["id"]: x["sum"] for x in out["apt"]}
        assert light["updated"] == out["updated"] and "renotice" not in light
        first = len(H.hits)
        assert H.hits.count("getAPTLttotPblancCmpet") == 6       # 접수 전인 C는 받지 않는다
        # 4) 다음 날 수집: 주택형은 다시 받지 않고, 접수 끝난 지 45일 넘은 단지(B, E)의 경쟁률도 다시 받지 않는다
        H.hits.clear()
        before = (Path(tmp) / "cheongyak.json").read_bytes() + (Path(tmp) / "cheongyak_full.json").read_bytes()
        r = run({"DATA_GO_KR_KEY": "TEST+KEY/==", "CY_API_BASE": base}, tmp)
        assert r.returncode == 0, r.stdout + r.stderr
        after = (Path(tmp) / "cheongyak.json").read_bytes() + (Path(tmp) / "cheongyak_full.json").read_bytes()
        assert after == before and "바뀐 내용 없음" in r.stdout   # 그대로면 다시 쓰지 않는다
        meta = json.loads((Path(tmp) / "meta.json").read_text(encoding="utf-8"))["cheongyak"]
        assert meta["sites"] == 7 and meta["checked"] >= meta["updated"]
        assert H.hits.count("getAPTLttotPblancMdl") == 0, H.hits
        assert H.hits.count("getAPTLttotPblancCmpet") == 3, H.hits   # A(30일 전), D·F(경쟁률 없음)
        out2 = json.loads((Path(tmp) / "cheongyak_full.json").read_text(encoding="utf-8"))
        assert {x["id"]: x["sum"] for x in out2["apt"]} == {x["id"]: x["sum"] for x in out["apt"]}
        print(r.stdout)
        second = len(H.hits)
        # 5) 시간이 모자라면 받은 데까지만 저장하고, 다음 실행에서 이어 받는다
        with tempfile.TemporaryDirectory() as tmp2:
            r = run({"DATA_GO_KR_KEY": "TEST+KEY/==", "CY_API_BASE": base, "CY_BUDGET_MIN": "-1"}, tmp2)
            assert r.returncode == 0, r.stdout + r.stderr
            part = json.loads((Path(tmp2) / "cheongyak.json").read_text(encoding="utf-8"))
            assert part["todo"] == 7 and {x["status"] for x in part["apt"]} == {"todo"}, part["todo"]
            r = run({"DATA_GO_KR_KEY": "TEST+KEY/==", "CY_API_BASE": base}, tmp2)
            full = json.loads((Path(tmp2) / "cheongyak_full.json").read_text(encoding="utf-8"))
            assert full["todo"] == 0 and {x["id"]: x["sum"] for x in full["apt"]} == {x["id"]: x["sum"] for x in out["apt"]}
        # 6) 받을 단지가 많으면 표 전체를 받는다. 결과는 단지별로 받을 때와 같아야 한다
        with tempfile.TemporaryDirectory() as tmp3:
            H.hits.clear()
            r = run({"DATA_GO_KR_KEY": "TEST+KEY/==", "CY_API_BASE": base, "CY_BULK_OVER": "0", "CY_PER_PAGE": "3"}, tmp3)
            assert r.returncode == 0 and "표 전체" in r.stdout, r.stdout + r.stderr
            whole = json.loads((Path(tmp3) / "cheongyak_full.json").read_text(encoding="utf-8"))
            assert {x["id"]: x["sum"] for x in whole["apt"]} == {x["id"]: x["sum"] for x in out["apt"]}
            assert {x["id"]: x["status"] for x in whole["apt"]} == {x["id"]: x["status"] for x in out["apt"]}
            assert H.hits.count("getAPTLttotPblancCmpet") == 1 and H.hits.count("getAPTLttotPblancMdl") == 1, H.hits
    print(f"시험 통과 · 첫 수집 호출 {first}회, 다음 날 {second}회")


if __name__ == "__main__":
    main()
