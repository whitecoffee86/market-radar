"""국토부 미분양주택현황(한국부동산원 R-ONE 제공, 월별·시군구) → data/unsold.json

환경변수: RONE_API_KEY(필수), UNSOLD_SINCE(기본 201501), RONE_FULL=1(처음부터), 시험용 RONE_API_URL·RONE_DATA_DIR·GEO_JSON

data/unsold.json
  months : ["202201", ...]
  v      : {지도코드: [달마다 호수, 없는 달은 null]}
  city   : {"수원시@31": [...]}     구 단위 숫자가 없는 시(시 전체)
  cof    : {"31014": "수원시@31"}   그 시에 속한 구
  note   : {지도코드: "설명"}        구역 개편으로 다른 이름을 쓴 곳
"""
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rone  # noqa: E402  (fetch, KEY, SIDO, KST, log 를 같이 쓴다)

TABLE = "T237973129847263"
VER = 3   # 저장 방식·시작 달이 바뀌면 올린다 → 처음부터 다시 받음 (3: 2015년부터 10년)
SINCE = os.environ.get("UNSOLD_SINCE", "").strip() or "201501"
GWANGJU_GU = {"동구", "서구", "남구", "북구", "광산구"}
# 인천 2026-07 개편: 새 구가 있는 달은 새 구(우선순위 1), 없으면 옛 구(0). 같은 순위끼리는 더한다.
# 옛 중구 땅 일부가 제물포구로 넘어가 중구·동구를 따로 보면 숫자가 튄다 → 둘을 합친 값(개편 뒤 영종구+제물포구)으로 본다
JD = ("city", "중구·동구@23", ["23010", "23020"])
INCHEON = {"서해구": ("geo", "23080", 1), "검단구": ("geo", "23080", 1), "미추홀구": ("geo", "23030", 1),
           "(구)서구": ("geo", "23080", 0), "(구)남구": ("geo", "23030", 0),
           "영종구": JD + (1,), "제물포구": JD + (1,), "(구)중구": JD + (0,), "(구)동구": JD + (0,)}
NOTE = {"23010": "2026.07부터 영종구+제물포구", "23020": "2026.07부터 영종구+제물포구", "23080": "2026.07부터 서해구+검단구"}
SIDOS = ("11", "21", "22", "23", "24", "25", "26", "29", "31", "32", "33", "34", "35", "36", "37", "38", "39")
OLD_NAMES = {"여주군", "청원군", "연기군", "당진군", "마산시", "진해시"}


def mapper():
    recs = json.load(open(rone.GEO, encoding="utf-8"))
    sgg = {(r["c"][:2], r["n"]): r["c"] for r in recs if r["t"] == "sgg"}
    cities = {}
    for r in recs:
        if r["t"] == "sgg" and " " in r["n"]:
            cities.setdefault((r["c"][:2], r["n"].split(" ")[0]), []).append(r["c"])

    def f(full):
        """→ ("geo", 코드, 순위) | ("city", 키, 구 코드들, 순위) | None"""
        p = full.split(">")
        if len(p) != 2:
            return None
        top, name = p
        if top == "전국":
            return ("geo", "00", 1) if name == "계" else None
        if top == "전남광주":
            if name == "계":
                return None
            if name == "(구)광주":
                return ("geo", "24", 0)
            if name == "(구)전남":
                return ("geo", "36", 0)
            s = "24" if name in GWANGJU_GU else "36"
            c = sgg.get((s, name))
            return ("geo", c, 1) if c else None
        s = rone.SIDO.get(top)
        if not s:
            return None
        if name == "계":
            return ("geo", s, 1)
        if s == "23" and name in INCHEON:
            return INCHEON[name]
        if top == "대구" and name == "군위군":
            return ("geo", "37310", 1)
        if top == "세종" and name == "세종시":
            return ("geo", "29010", 1)
        if name in OLD_NAMES:
            return None
        c = sgg.get((s, name))
        if c:
            return ("geo", c, 1)
        if (s, name) in cities:
            return ("city", name + "@" + s, cities[(s, name)], 1)
        return None
    return f


def main():
    if not rone.KEY:
        sys.exit("::error::RONE_API_KEY 가 없습니다.")
    path = os.path.join(rone.DATA, "unsold.json")
    old = None
    if not rone.FULL and os.path.exists(path):
        try:
            old = json.load(open(path, encoding="utf-8"))
        except Exception:
            old = None
    if old and old.get("ver") != VER:
        old = None
    f = mapper()
    # 지난 값: (종류, 키) → {달: 값}
    val, cof = {}, {}
    if old:
        for c, a in old["v"].items():
            val[("geo", c)] = {m: x for m, x in zip(old["months"], a) if x is not None}
        for k, a in old["city"].items():
            val[("city", k)] = {m: x for m, x in zip(old["months"], a) if x is not None}
        cof = dict(old["cof"])
        start = old["months"][max(0, len(old["months"]) - 3)]     # 최근 석 달은 고쳐졌을 수 있다
    else:
        start = SINCE
    rone.log("미분양 받기 시작 달", start)
    names = {x["ITM_ID"]: x["ITM_FULLNM"] for x in rone.fetch(TABLE, kind="Itm") if x.get("ITM_TAG") == "분류"}
    rows = rone.fetch(TABLE, start, cycle="MM")
    rone.log("미분양 지역", len(names), "행", len(rows))
    got, skipped = {}, set()
    for r in rows:
        if r.get("DTA_VAL") is None:
            continue
        full = names.get(r.get("CLS_ID")) or r.get("CLS_FULLNM") or ""
        m = f(full)
        if not m:
            skipped.add(full or "번호 %s" % r.get("CLS_ID"))
            continue
        mon = r["WRTTIME_IDTFR_ID"]
        x = int(round(float(r["DTA_VAL"])))
        if m[0] == "city":
            k = ("city", m[1], m[3])
            got.setdefault(k, {}).setdefault(mon, 0)
            got[k][mon] += x
            for c in m[2]:
                cof[c] = m[1]
        else:
            k = ("geo", m[1], m[2])
            got.setdefault(k, {}).setdefault(mon, 0)
            got[k][mon] += x
    # 같은 코드에 순위가 둘(인천 옛 구·새 구, 광주·전남 옛 합계·새 계)이면 달마다 높은 순위를 쓴다
    by = {}
    for (kind, key, pr), d in got.items():
        by.setdefault((kind, key), {})[pr] = d
    for k, prs in by.items():
        cur = val.setdefault(k, {})
        months = set().union(*prs.values())
        for mon in months:
            for pr in sorted(prs, reverse=True):
                if mon in prs[pr]:
                    cur[mon] = prs[pr][mon]
                    break
    # 광주·전남 시도 합계: 개편 뒤에는 따로 없으므로(전남광주 계만 있음) 구·시군을 더해 채운다
    for s_ in ("24", "36"):
        kids = [k for k in val if k[0] == "geo" and len(k[1]) == 5 and k[1][:2] == s_]
        if not kids:
            continue
        tot = val.setdefault(("geo", s_), {})
        p0 = by.get(("geo", s_), {}).get(0, {})
        for mon in set().union(*[val[k] for k in kids]):
            if mon in p0 or not all(mon in val[k] for k in kids):
                continue
            if mon >= start or mon not in tot:
                tot[mon] = sum(val[k][mon] for k in kids)
    # 인천 중구·동구는 합친 값만 쓴다(예전에 따로 저장한 값이 있으면 지운다)
    for c in JD[2]:
        val.pop(("geo", c), None)
    # 전국 합계: 원자료에 없는 달은 시도 17곳을 더한다
    nat = val.setdefault(("geo", "00"), {})
    p0 = by.get(("geo", "00"), {}).get(1, {})
    for mon in set().union(*[val.get(("geo", s_), {}) for s_ in SIDOS]):
        if mon not in p0 and all(mon in val.get(("geo", s_), {}) for s_ in SIDOS):
            nat[mon] = sum(val[("geo", s_)][mon] for s_ in SIDOS)
    months = sorted(set().union(*val.values()) if val else [])
    out = {"ver": VER, "asof": datetime.now(rone.KST).isoformat(timespec="seconds"), "months": months,
           "v": {k[1]: [d.get(m) for m in months] for k, d in sorted(val.items()) if k[0] == "geo" and d},
           "city": {k[1]: [d.get(m) for m in months] for k, d in sorted(val.items()) if k[0] == "city" and d},
           "cof": cof, "note": NOTE, "skipped": sorted(skipped)}
    os.makedirs(rone.DATA, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(out, fp, ensure_ascii=False, separators=(",", ":"))
    geo = json.load(open(rone.GEO, encoding="utf-8"))
    miss = [r["n"] for r in geo if r["t"] == "sgg" and r["c"] not in out["v"] and r["c"] not in cof]
    rone.log("미분양 달", len(months), months[0] if months else "", "~", months[-1] if months else "", "· 지역", len(out["v"]), "· 시 전체", len(out["city"]),
             "· 전국", out["v"].get("00", [None])[-1])
    rone.log("맞출 곳이 없어 뺀 지역", len(skipped), ":", ", ".join(sorted(skipped)))
    rone.log("미분양 숫자가 없는 시군구", len(miss), ":", ", ".join(miss))


if __name__ == "__main__":
    main()
