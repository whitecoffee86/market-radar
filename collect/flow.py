"""분양 계약률·사람 흐름 → data/flow.json  (둘 다 KOSIS 오픈API, 키는 KOSIS_API_KEY)

① HUG 민간아파트 평균 초기분양률 (주택도시보증공사 · 민간아파트분양시장동향, 분기 · 시도·권역)
   분양을 시작한 지 3개월 넘고 6개월 안 된 민간 분양 단지의 평균 분양률(계약 기준).
② 시군구별 이동자수 (통계청 국내인구이동통계, 월 · 전입신고 기준)
   시군구 안에서 옮긴 사람 / 같은 시도 다른 시군구에서 온 사람 / 다른 시도에서 온 사람 / 나간 사람.

KOSIS 의 시군구 코드는 행정표준코드(종로구 11110)라 지도 코드(2018년 통계청 경계, 종로구 11010)와 다르다. 이름으로 맞춘다.
7일에 한 번만 다시 받는다(FLOW_FORCE=1 이면 바로). 키 값은 로그에 찍지 않는다.
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("FLOW_OUT") or ROOT / "data" / "flow.json")
URL = os.environ.get("KOSIS_URL") or "https://kosis.kr/openapi/Param/statisticsParameterData.do"
KST = dt.timezone(dt.timedelta(hours=9))
HUG = ("414", "DT_41401N_008")          # 지역별 민간아파트 평균 초기분양률
MOVE = ("101", "DT_1B26001_A01")        # 시군구별 이동자수
QUARTERS, MONTHS = 48, 24
ITEMS = ["T30", "T31", "T40", "T32", "T50"]     # 시군구 안 · 같은 시도에서 전입 · 다른 시도에서 전입 · 같은 시도로 전출 · 다른 시도로 전출
COLS = ["시군구 안에서 이동", "같은 시도 다른 시군구에서 전입", "다른 시도에서 전입", "같은 시도 다른 시군구로 전출", "다른 시도로 전출"]
AREA = {"전국": "00", "수도권": "cap", "기타지방": "etc"}                      # 권역 이름 → 열쇠 (5대광역시 및 세종 → met)


def log(*a):
    print(*a, flush=True)


def now():
    return dt.datetime.now(KST)


def older(iso, days):
    try:
        return (now() - dt.datetime.fromisoformat(iso)).days >= days
    except (TypeError, ValueError):
        return True


def num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def fetch(key, org, tbl, prd, n, itm="ALL"):
    q = {"method": "getList", "apiKey": key, "itmId": itm, "objL1": "ALL", "objL2": "", "format": "json", "jsonVD": "Y",
         "prdSe": prd, "newEstPrdCnt": n, "orgId": org, "tblId": tbl}
    last = None
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=90) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            if isinstance(d, dict):                    # 오류는 {"err": "..", "errMsg": ".."} 로 온다
                raise RuntimeError(f"KOSIS 오류 {d.get('err')} {d.get('errMsg')}")
            return d
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            time.sleep(4 + 4 * k)
    raise RuntimeError(f"KOSIS 응답 없음: {type(last).__name__}")


# ── ① 초기분양률
def hug_parse(rows, sido_code):
    """KOSIS 행 → (분기 목록, {열쇠: [분기별 %]}). 열쇠는 지도 시도 코드, 전국 00, 수도권 cap, 5대광역시·세종 met, 기타지방 etc."""
    qs = sorted({str(r.get("PRD_DE")) for r in rows if r.get("PRD_DE")})
    at = {q: i for i, q in enumerate(qs)}
    reg = {}
    for r in rows:
        nm, q, v = (r.get("C1_NM") or "").strip(), str(r.get("PRD_DE") or ""), num(r.get("DT"))
        key = AREA.get(nm) or ("met" if nm.startswith("5대광역시") else sido_code.get(nm))
        if not key or q not in at:
            continue
        ser = reg.setdefault(key, [None] * len(qs))
        if v is not None and 0 <= v <= 100:
            ser[at[q]] = round(v, 1)
    return qs, {k: s for k, s in reg.items() if any(x is not None for x in s)}


# ── ② 전입·전출
def move_names(rows, ag):
    """C1 코드 → (지도 시도 코드, 맞춰 볼 시군구 이름). 시 아래 구(41111 장안구)는 '수원시 장안구'로 잇는다."""
    nm = {}
    for r in rows:
        c = str(r.get("C1") or "")
        if c and c not in nm:
            nm[c] = "".join((r.get("C1_NM") or "").split())      # '동  구'처럼 칸을 띄워 적은 이름이 있다
    sido = {}
    for c, n in nm.items():
        if len(c) == 2 and c != "00":
            sido[c] = ag.sido_of(n, None)                         # 'GJ' = 광주·전남(통합 뒤 한 시도로 묶여 나온다)
    out = {}
    for c, n in nm.items():
        if len(c) != 5 or not sido.get(c[:2]):
            continue
        par = nm.get(c[:4] + "0")
        child = c[-1] != "0" and par and par.endswith("시") and n.endswith("구") and par != n
        out[c] = (sido[c[:2]], (par + " " + n) if child else n)
    return nm, sido, out


def move_build(by_item, ag, geo):
    """{항목: KOSIS 행} → (달 목록, {지도 코드: [항목별 [달별 명]]}, 못 맞춘 이름)"""
    rows_all = [r for L in by_item.values() for r in L]
    months = sorted({str(r.get("PRD_DE")) for r in rows_all if r.get("PRD_DE")})[-MONTHS:]
    at = {m: i for i, m in enumerate(months)}
    nm, sido, names = move_names(rows_all, ag)
    sgg = {}
    for g in geo:
        if g.get("t") == "sgg":
            sgg.setdefault(g["c"][:2], {})[g["n"]] = g["c"]
    full = {c: names_[0] for _, c, names_ in __import__("addr_geo").SIDO_FULL}      # 지도 시도 코드 → '경기도'
    exact, fuzzy, miss, city = {}, {}, [], {}
    for c, (sc, name) in names.items():
        if sc == "GJ":                                            # 시·군이면 전남, 구면 광주
            sc = "36" if name in sgg.get("36", {}) else "24"
        hit = sgg.get(sc, {}).get(name)
        if hit:
            exact[c] = hit
            continue
        kids = [v for k, v in sgg.get(sc, {}).items() if k.startswith(name + " ")]
        if kids:                                                  # 구가 있는 시(수원시): 이 통계는 시 단위까지만 나온다 → 구마다 시 값을 넣고 표시해 둔다
            city[c] = (name, kids)
            continue
        code = ag(full.get(sc, "") + " " + name, None)
        if code:
            fuzzy[c] = code
        else:
            miss.append(nm.get(c[:2], "")[:2] + " " + name)
    val = {}                                                      # (지도 코드, 정확?) → 항목 → 달 → 합
    for i, itm in enumerate(ITEMS):
        for r in by_item.get(itm, []):
            c, m, v = str(r.get("C1") or ""), str(r.get("PRD_DE") or ""), num(r.get("DT"))
            if v is None or m not in at:
                continue
            for kind, table in (("e", exact), ("f", fuzzy)):
                code = table.get(c)
                if code:
                    cell = val.setdefault((code, kind), [[None] * len(months) for _ in ITEMS])
                    cell[i][at[m]] = (cell[i][at[m]] or 0) + int(v)
    cityof = {}
    for i, itm in enumerate(ITEMS):                               # 시 단위 줄 → 그 시의 구들(구 줄이 따로 있으면 그쪽이 이긴다)
        for r in by_item.get(itm, []):
            c, m, v = str(r.get("C1") or ""), str(r.get("PRD_DE") or ""), num(r.get("DT"))
            if v is None or m not in at or c not in city:
                continue
            for kid in city[c][1]:
                if (kid, "e") in val:
                    continue
                cell = val.setdefault((kid, "c"), [[None] * len(months) for _ in ITEMS])
                cell[i][at[m]] = int(v)
                cityof[kid] = city[c][0]
    out = {}
    for code in sorted({k[0] for k in val if k[1] != "c"}):
        e, f = val.get((code, "e")), val.get((code, "f"))
        # 달마다: 이름이 그대로 맞는 줄이 있으면 그 값, 없으면(2018년 뒤 생긴 구) 그 자리로 묶이는 줄의 합
        out[code] = [[(e[i][j] if e and e[i][j] is not None else (f[i][j] if f else None)) for j in range(len(months))] for i in range(len(ITEMS))]
    for (code, kind), cell in val.items():
        if kind == "c" and code not in out:
            out[code] = cell
    return months, out, sorted(set(miss)), {k: v for k, v in cityof.items() if k in out and (k, "e") not in val}


def build(key, old):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from addr_geo import AddrGeo
    os.environ.setdefault("GEO_JSON", str(ROOT / "geo.json"))
    ag = AddrGeo()
    geo = json.loads((ROOT / "geo.json").read_text(encoding="utf-8"))
    sido_code = {g["n"]: g["c"] for g in geo if g.get("t") == "sido"}
    doc = {"v": 1, "checked": now().isoformat(timespec="seconds")}
    try:
        qs, reg = hug_parse(fetch(key, *HUG, "Q", QUARTERS), sido_code)
        if not reg.get("00"):
            raise RuntimeError("전국 값이 없음")
        doc["hug"] = {"src": "주택도시보증공사 민간아파트 분양시장 동향 · 평균 초기분양률 (KOSIS)",
                      "note": "분양 시작 뒤 3개월 넘고 6개월 안 된 민간 분양 단지의 평균 분양률(계약 기준) · 분기 · 시도 단위", "q": qs, "r": reg}
        log(f"초기분양률: {qs[0]}~{qs[-1]} · 지역 {len(reg)} · 전국 {reg['00'][-1]}%")
    except Exception as e:  # noqa: BLE001
        log(f"::warning::초기분양률 받지 못함: {e}")
        if old.get("hug"):
            doc["hug"] = old["hug"]
    try:
        by_item = {itm: fetch(key, *MOVE, "M", MONTHS, itm) for itm in ITEMS}
        months, g, miss, cityof = move_build(by_item, ag, geo)
        if len(g) < 200:
            raise RuntimeError(f"맞춘 시군구가 {len(g)}곳뿐")
        doc["mv"] = {"src": "통계청 국내인구이동통계 · 시군구별 이동자수 (KOSIS)", "note": "전입신고 기준 · 사람 수(세대 아님) · 매매·전월세 구분 없음",
                     "months": months, "cols": COLS, "g": g, "city": cityof}       # city: 구가 아니라 시 전체 값이 들어간 곳
        lost = sorted(x["n"] for x in geo if x.get("t") == "sgg" and x["c"] not in g)
        log(f"전입·전출: {months[0]}~{months[-1]} · 시군구 {len(g)} (시 값으로 채운 구 {len(cityof)})" + (f" · 못 맞춘 이름 {len(miss)}: {miss[:40]}" if miss else "")
            + (f" · 지도에 있는데 빈 곳 {len(lost)}: {lost[:40]}" if lost else ""))
    except Exception as e:  # noqa: BLE001
        log(f"::warning::전입·전출 받지 못함: {e}")
        if old.get("mv"):
            doc["mv"] = old["mv"]
    return doc


def main():
    key = (os.environ.get("KOSIS_API_KEY") or "").strip()
    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8"))
        except ValueError:
            old = {}
    if not key:
        log("::notice::KOSIS_API_KEY 가 없어 초기분양률·전입전출 수집을 건너뜁니다.")
        return 0
    if old.get("hug") and old.get("mv") and not older(old.get("checked"), 7) and not os.environ.get("FLOW_FORCE"):
        log("초기분양률·전입전출: 7일 안에 확인함 — 건너뜀")
        return 0
    doc = build(key, old)
    if not doc.get("hug") and not doc.get("mv"):
        log("::warning::하나도 받지 못해 지난 파일을 둡니다.")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"저장: {OUT.name} {OUT.stat().st_size // 1024}KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
