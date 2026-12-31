"""한국부동산원 R-ONE 주간 아파트 매매·전세 가격지수 → data/rone.json

환경변수
  RONE_API_KEY   R-ONE Open API 인증키 (필수)
  RONE_SINCE     처음 받을 주(YYYYWW, 기본 202301)
  RONE_FULL      1 이면 처음부터 다시 받는다
  RONE_API_URL, RONE_DATA_DIR, GEO_JSON  시험용

지역은 통계청 2018 지도(geo.json)의 시도·시군구 코드로 맞춘다. 권역(경부1권 등)은 건너뛰고
'시도 + 시군구 이름'으로 찾는다. 2018 지도에 없는 개편 지역은 MANUAL 에 적은 대로 대신 쓴다.

data/rone.json
  weeks : ["2023-01-02", ...]  (주 시작일)
  wids  : ["202301", ...]      (R-ONE 시점 코드)
  sale / rent : {코드: [첫 주 번호, 첫 값×1000, 차이, 차이, ...]}  null 은 그 주 값 없음
  src   : {코드: "부동산원 지역 이름"}  (이름이 다르게 대응된 곳만)
  asof, skipped(맞출 곳이 없는 부동산원 지역)
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

KEY = os.environ.get("RONE_API_KEY", "").strip()
URL = os.environ.get("RONE_API_URL", "https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do")
DATA = os.environ.get("RONE_DATA_DIR", "data")
GEO = os.environ.get("GEO_JSON", "geo.json")
SINCE = os.environ.get("RONE_SINCE", "").strip() or "202301"
WAITS = [int(x) for x in (os.environ.get("RONE_WAITS") or "0,2,6,15").split(",")]     # 답이 없을 때 다시 묻기 전 기다리는 초
FULL = os.environ.get("RONE_FULL", "") == "1"
TABLES = {"sale": "T244183132827305", "rent": "T247713133046872"}
SIDO = {"서울": "11", "부산": "21", "대구": "22", "인천": "23", "광주": "24", "대전": "25", "울산": "26", "세종": "29",
        "경기": "31", "강원": "32", "충북": "33", "충남": "34", "전북": "35", "전남": "36", "경북": "37", "경남": "38", "제주": "39"}
# 2018 지도 코드 ← 부동산원 지역(개편으로 이름이 바뀐 곳)
MANUAL = {"인천>영종구": ["23010"], "인천>제물포구": ["23020"], "인천>서해구": ["23080"], "세종": ["29", "29010"]}
# 2026-07 인천 구역 개편 전 기록(분류표에서는 빠지고 번호만 남음). 새 구 값 앞에 이어 붙인다.
OLD = {"23010": (50125, "옛 중구"), "23020": (50126, "옛 동구"), "23080": (50131, "옛 서구")}
KST = timezone(timedelta(hours=9))


def log(*a):
    print(*a, flush=True)


def fetch(table, start=None, end=None, kind="Data", cycle="WK", **extra):
    rows, page = [], 1
    while True:
        q = {"KEY": KEY, "Type": "json", "STATBL_ID": table, "pIndex": page, "pSize": 1000, **extra}
        if kind == "Data":
            q.update(DTACYCLE_CD=cycle, START_WRTTIME=start)
        if end:
            q["END_WRTTIME"] = end
        u = URL.replace("SttsApiTblData", "SttsApi" + ("Tbl" if kind == "Data" else "TblItm") + ("Data" if kind == "Data" else "")) + "?" + urllib.parse.urlencode(q)
        d, err = None, ""
        for w in WAITS:
            time.sleep(w)
            try:
                d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read().decode("utf-8", "replace"))
                break
            except Exception as e:  # 키가 담긴 주소는 찍지 않는다
                err = type(e).__name__
        if d is None:
            if os.environ.get("GITHUB_OUTPUT"):     # 서버가 멈춘 것이라고 남긴다 → 나중에 rone_again.py 가 다시 받고 알릴지 정한다
                with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                    f.write("noresp=1\n")
            sys.exit("::warning::부동산원 API 응답 없음 (" + err + ")")
        body = d.get("SttsApiTblData" if kind == "Data" else "SttsApiTblItm")
        if not body:
            r = d.get("RESULT") or {}
            code, msg = r.get("CODE", ""), r.get("MESSAGE", "")
            if code == "INFO-200":  # 해당하는 데이터가 없습니다
                return rows
            sys.exit("::error::부동산원 API 오류 " + code + " " + msg)
        total = body[0]["head"][0]["list_total_count"]
        rows += body[1]["row"]
        if len(rows) >= total or not body[1]["row"]:
            return rows
        page += 1


def build_map():
    recs = json.load(open(GEO, encoding="utf-8"))
    by = {}
    for r in recs:
        if r["t"] == "sgg":
            by[(r["c"][:2], r["n"])] = r["c"]

    def code_of(full):
        parts = full.split(">")
        if parts[0] == "전남광주":
            parts = parts[1:]
            if not parts:
                return []
        if full in MANUAL:
            return MANUAL[full]
        if len(parts) == 1:
            c = "00" if parts[0] == "전국" else SIDO.get(parts[0])
            return [c] if c else []
        s = SIDO.get(parts[0])
        if not s:
            return []
        leaf = [p for p in parts[1:] if not (p.endswith("권") or p.endswith("지역"))]
        c = by.get((s, " ".join(leaf))) if leaf else None
        return [c] if c else []
    return code_of


def main():
    if not KEY:
        sys.exit("::error::RONE_API_KEY 가 없습니다. GitHub Secrets 에 등록해 주세요.")
    code_of = build_map()
    geo_name = {r["c"]: r["n"] for r in json.load(open(GEO, encoding="utf-8"))}
    path = os.path.join(DATA, "rone.json")
    old = None
    if not FULL and os.path.exists(path):
        try:
            old = json.load(open(path, encoding="utf-8"))
        except Exception:
            old = None
    # 지난 값 풀기
    val = {"sale": {}, "rent": {}}
    wk = {}
    if old and old.get("wids"):
        for i, w in enumerate(old["wids"]):
            wk[w] = old["weeks"][i]
        for m in ("sale", "rent"):
            for c, f in old[m].items():
                i, x = f[0], None
                for d in f[1:]:
                    if d is None:
                        i += 1
                        continue
                    x = d if x is None else x + d
                    val[m].setdefault(c, {})[old["wids"][i]] = x
                    i += 1
        start = old["wids"][max(0, len(old["wids"]) - 4)]  # 최근 4주는 고쳐졌을 수 있어 다시 받는다
    else:
        start = SINCE
    log("받기 시작 주", start, "(처음부터)" if not old else "")
    src, skipped = {c: v for c, v in (old.get("src", {}) if old else {}).items() if c in OLD}, set()
    for m, table in TABLES.items():
        names = {x["ITM_ID"]: x["ITM_FULLNM"] for x in fetch(table, kind="Itm") if x.get("ITM_TAG") == "분류"}   # 지역 번호 → 이름
        rows = fetch(table, start)
        log(m, "지역", len(names), "행", len(rows))
        for r in rows:
            if r.get("ITM_NM") not in (None, "지수") or r.get("DTA_VAL") is None:
                continue
            full = names.get(r.get("CLS_ID")) or r.get("CLS_FULLNM")
            if not full:
                skipped.add("번호 %s" % r.get("CLS_ID"))
                continue
            cs = code_of(full)
            if not cs:
                skipped.add(full)
                continue
            w = r["WRTTIME_IDTFR_ID"]
            wk[w] = r["WRTTIME_DESC"][:10]
            for c in cs:
                val[m].setdefault(c, {})[w] = round(float(r["DTA_VAL"]) * 1000)
                if c in OLD and c not in src:
                    src[c] = " ".join(full.split(">"))
    # 인천: 새 구 값이 시작되기 전 주는 옛 구 값에 비율을 맞춰 이어 붙인다(한 번 붙이면 파일에 남는다)
    for c, (oid, oname) in OLD.items():
        for m, table in TABLES.items():
            n = val[m].get(c)
            if not n or min(n) <= SINCE:
                continue
            o = {}
            for r in fetch(table, SINCE, CLS_ID=oid):
                if r.get("DTA_VAL") is not None and r.get("ITM_NM") in (None, "지수"):
                    o[r["WRTTIME_IDTFR_ID"]] = float(r["DTA_VAL"]) * 1000
                    wk[r["WRTTIME_IDTFR_ID"]] = r["WRTTIME_DESC"][:10]
            first = min(n)
            before = [w for w in o if w < first]
            if not before:
                continue
            link = first if first in o else max(before)     # 겹치는 주가 없으면 바로 앞 주에서 변화 없음으로 본다
            k = n[first] / o[link]
            for w in before:
                n[w] = round(o[w] * k)
            if " 전은 " not in src.get(c, ""):
                src[c] = (src.get(c) or c) + " · " + wk[first][2:7].replace("-", ".") + " 전은 " + oname
            log("이어 붙임", c, m, oname, len(before), "주")
    wids = sorted(wk)
    out = {"asof": datetime.now(KST).isoformat(timespec="seconds"), "weeks": [wk[w] for w in wids], "wids": wids, "src": src}
    for m in ("sale", "rent"):
        enc = {}
        for c, d in sorted(val[m].items()):
            idx = [i for i, w in enumerate(wids) if w in d]
            if not idx:
                continue
            f, x = [idx[0]], None
            for w in wids[idx[0]:]:
                if w not in d:
                    f.append(None)
                    continue
                f.append(d[w] if x is None else d[w] - x)
                x = d[w]
            enc[c] = f
        out[m] = enc
    leaf = [c for c in out["sale"] if len(c) == 5]
    out["skipped"] = sorted(skipped)
    os.makedirs(DATA, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(out, fp, ensure_ascii=False, separators=(",", ":"))
    log("주", len(wids), wids[0] if wids else "", "~", wids[-1] if wids else "", "· 지역 매매", len(out["sale"]), "(시군구", len(leaf), ") 전세", len(out["rent"]))
    log("맞출 곳이 없어 뺀 부동산원 지역", len(skipped), ":", ", ".join(sorted(skipped)))
    if wids:
        last = wids[-1]
        miss = [r["n"] for r in json.load(open(GEO, encoding="utf-8")) if r["t"] == "sgg" and r["c"] not in out["sale"]]
        log("부동산원 주간 지수가 없는 시군구", len(miss), "곳:", ", ".join(miss))


if __name__ == "__main__":
    main()
