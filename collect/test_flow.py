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
print("flow 시험 통과:", len(g), "곳")
