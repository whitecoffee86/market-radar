"""flow.py 시험: KOSIS 를 부르지 않고 지어낸 행으로 이름 맞추기·합치기를 본다."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("GEO_JSON", str(ROOT / "geo.json"))
import json  # noqa: E402

import flow  # noqa: E402
from addr_geo import AddrGeo  # noqa: E402

ag = AddrGeo()
geo = json.loads((ROOT / "geo.json").read_text(encoding="utf-8"))
sido_code = {g["n"]: g["c"] for g in geo if g.get("t") == "sido"}
code_of = {g["n"]: g["c"] for g in geo if g.get("t") == "sgg"}

# ① 초기분양률
rows = [{"C1_NM": n, "PRD_DE": q, "DT": v} for n, q, v in [
    ("전국", "202602", "62.2"), ("전국", "202603", "68.5"), ("경기", "202602", "70.1"), ("경기", "202603", "81.25"),
    ("수도권", "202603", "88"), ("5대광역시 및 세종특별자치시", "202603", "55.5"), ("기타지방", "202603", "41"),
    ("제주", "202602", "-"), ("제주", "202603", ""), ("세종", "202603", "130")]]          # '-'·빈칸·범위 밖은 비운다
qs, reg = flow.hug_parse(rows, sido_code)
assert qs == ["202602", "202603"], qs
assert reg["00"] == [62.2, 68.5] and reg["31"] == [70.1, 81.2 if round(81.25, 1) == 81.2 else 81.3], reg
assert reg["cap"] == [None, 88.0] and reg["met"] == [None, 55.5] and reg["etc"] == [None, 41.0], reg
assert "39" not in reg and "29" not in reg, reg

# ② 전입·전출: 행정표준코드 → 지도 코드
names = [("00", "전국"), ("11", "서울특별시"), ("11110", "종로구"), ("11215", "광진구"), ("41", "경기도"), ("41110", "수원시"), ("41111", "장안구"),
         ("41190", "부천시"), ("41192", "원미구"), ("41590", "화성시"), ("28", "인천광역시"), ("28110", "중구"), ("28125", "영종구"), ("28127", "제물포구"),
         ("29", "광주광역시"), ("29110", "동  구"), ("36", "세종특별자치시"), ("36110", "세종시"), ("27", "대구광역시"), ("27720", "군위군"), ("48", "경상남도"), ("48999", "없는군"),
         ("46", "전남광주통합특별시"), ("46110", "목포시"), ("46910", "광산구"), ("43", "충청북도"), ("43110", "청주시")]


def mk(itm, vals):
    """vals: {C1: {달: 값}}"""
    out = []
    for c, n in names:
        for m, v in (vals.get(c) or {}).items():
            out.append({"C1": c, "C1_NM": n, "PRD_DE": m, "DT": str(v), "ITM_ID": itm})
        if c not in vals:
            out.append({"C1": c, "C1_NM": n, "PRD_DE": "202609", "DT": "1", "ITM_ID": itm})
    return out


by = {itm: mk(itm, {}) for itm in flow.ITEMS}
by["T30"] = mk("T30", {"11110": {"202609": 100, "202610": 110}, "41111": {"202610": 7}, "41110": {"202610": 999},
                       "41190": {"202610": 50}, "41192": {"202610": 20},                       # 부천시 줄이 있으면 구 줄은 버린다
                       "28110": {"202609": 30}, "28125": {"202610": 4}, "28127": {"202610": 6}})   # 인천 중구 → (바뀐 뒤) 영종구+제물포구
months, g, miss, cityof = flow.move_build(by, ag, geo)
assert months == ["202609", "202610"], months
assert g[code_of["종로구"]][0] == [100, 110], g[code_of["종로구"]]
assert code_of["수원시 장안구"] in g and g[code_of["수원시 장안구"]][0][1] == 7 and code_of["수원시 장안구"] not in cityof     # 구 줄이 있으면 그 값
assert g[code_of["수원시 영통구"]][0][1] == 999 and cityof[code_of["수원시 영통구"]] == "수원시"                            # 구 줄이 없으면 시 값 + 표시
assert g[code_of["청주시 상당구"]][0][0] == 1 and cityof[code_of["청주시 상당구"]] == "청주시"
assert g[code_of["목포시"]][0][0] == 1 and g["24050"][0][0] == 1, "통합 시도 아래 전남 시·광주 구"
assert g["31050"][0][1] == 50, g["31050"]                                    # 부천시: 시 줄 그대로
assert g["23010"][0] == [30, 10], g["23010"]                                 # 인천 중구: 앞 달은 제 이름, 뒤 달은 새 구 둘의 합
assert g["24010"][0][0] == 1 and g["29010"][0][0] == 1 and g["37310"][0][0] == 1, "광주 동구·세종·군위"
assert g[code_of["광진구"]][1][0] == 1                                          # 다른 항목도 제자리에
assert miss == ["경상 없는군"], miss

# ③ 분양 대기: 부문 표에서 공공분양·민간분양만 한 번씩, 누계는 달마다 늘어난 양으로, 분양 실적은 순계의 분양+조합
def sec(c1, c2, sd, m, v):
    return {"C1_NM": c1, "C2_NM": c2, "C3_NM": sd, "PRD_DE": m, "DT": str(v)}


st_rows = [sec("총계", "총계", "전국", "202610", 999), sec("공공부문", "소계", "전국", "202610", 500), sec("합", "공공분양", "전국", "202610", 100), sec("LH", "공공분양", "전국", "202610", 100),
           sec("민간", "민간분양", "전국", "202610", 300), sec("민간", "민간임대", "전국", "202610", 50), sec("합", "공공분양", "경기", "202610", 40), sec("민간", "민간분양", "경기", "202610", 60),
           sec("합", "공공분양", "전남광주", "202610", 1), sec("민간", "민간분양", "전남광주", "202610", 9), sec("합", "공공분양", "경기", "202609", 0), sec("민간", "민간분양", "경기", "202609", 30),
           sec("합", "공공분양", "광주", "202609", 2), sec("민간", "민간분양", "광주", "202609", 3), sec("합", "공공분양", "전남", "202609", 0), sec("민간", "민간분양", "전남", "202609", 4)]
pm_rows = [sec("합", "공공분양", "경기", m, v) for m, v in (("202512", 900), ("202601", 10), ("202602", 25), ("202610", 70))] + [sec("민  간", "민간분양", "경기", m, v) for m, v in (("202601", 5), ("202602", 5))]
sale_rows = [{"C1_NM": c1, "C2_NM": c2, "C3_NM": lv, "ITM_NM": it, "PRD_DE": "202610", "DT": str(v)} for c1, c2, lv, it, v in [
    ("합계", "합계", "순계", "분양", 200), ("합계", "합계", "순계", "조합", 20), ("합계", "합계", "순계", "임대", 7), ("합계", "합계", "누계", "분양", 9999), ("수도권", "소계", "순계", "분양", 150),
    ("수도권", "합계", "순계", "분양", 150), ("수도권", "경기", "순계", "분양", 80), ("수도권", "경기", "순계", "조합", 5), ("수도권", "경기", "순계", "합계", 90), ("지방", "전남광주", "순계", "분양", 3)]]
months2, r2, merged2 = flow.pipe_build(st_rows, pm_rows, sale_rows, sido_code)
assert months2 == ["202609", "202610"], months2
assert r2["00"][0] == [None, 400] and r2["31"][0] == [30, 100], (r2["00"][0], r2["31"][0])              # 착공: 공공분양(합) + 민간분양, LH 줄을 또 세지 않는다
assert r2["00"][1] == [None, 220] and r2["00"][2] == [None, 200] and r2["31"][1] == [None, 85] and r2["31"][2] == [None, 80], r2["00"]
assert r2["24"][0] == [9, 10] and r2["36"][0] == [9, 10] and r2["36"][1] == [None, 3] and merged2 == {"24": "광주·전남 합계", "36": "광주·전남 합계"}, merged2
pm2 = flow.pipe_sector(pm_rows, cumulative=True)["경기"]
assert pm2["202601"] == 15 and pm2["202602"] == 15 and pm2["202610"] is None, pm2                          # 1월은 그대로, 2월은 1월과의 차, 앞 달이 없으면 비움
assert flow.ym_add("202601", -1) == "202512" and flow.ym_add("202610", -35) == "202311" and flow.ym_add("202512", 1) == "202601"
calls = []


def fake(key, org, tbl, prd, n, itm="ALL", **more):          # 최신 3달 → 그 앞 3달 → 그 앞 1달
    calls.append((n, more.get("startPrdDe"), more.get("endPrdDe")))
    if "startPrdDe" in more:
        return [{"PRD_DE": flow.ym_add(more["endPrdDe"], -i)} for i in range(n)]
    return [{"PRD_DE": flow.ym_add("202610", -i)} for i in range(n)]


real, flow.fetch = flow.fetch, fake
got = flow.fetch_months("k", "116", "T", 7, 3, objL2="ALL")
flow.fetch = real
assert calls == [(3, None, None), (3, "202605", "202607"), (1, "202604", "202604")], calls
assert sorted(r["PRD_DE"] for r in got) == [flow.ym_add("202604", i) for i in range(7)], got
print("flow 시험 통과:", len(g), "곳 · 분양 대기", len(r2), "시도")
