"""시군구 소득: 국세청 근로소득 연말정산 신고현황(KOSIS) → data/income.json

- 4.2.15 시·군·구별 근로소득 연말정산 신고현황(주소지)  orgId 133 · DT_133001N_4215  → 그 지역에 '사는' 직장인
- 4.2.14 시·군·구별 근로소득 연말정산 신고현황(원천징수지) orgId 133 · DT_133001N_4214 → 그 지역에 '있는 직장'
1인당 평균 총급여 = 총급여 ÷ 인원. 1년에 한 번(12월) 나오므로 30일에 한 번만 다시 확인한다.
KOSIS 오픈API 인증키(KOSIS_API_KEY)가 필요하다. 키 값은 로그에 찍지 않는다.
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("INCOME_OUT") or ROOT / "data" / "income.json")
URL = os.environ.get("KOSIS_URL") or "https://kosis.kr/openapi/Param/statisticsParameterData.do"
KST = dt.timezone(dt.timedelta(hours=9))
TABLES = {"home": "DT_133001N_4215", "work": "DT_133001N_4214"}
YEARS = 6


def log(*a):
    print(*a, flush=True)


def now():
    return dt.datetime.now(KST)


def older(iso, days):
    try:
        return (now() - dt.datetime.fromisoformat(iso)).days >= days
    except (TypeError, ValueError):
        return True


def fetch(key, tbl):
    q = {"method": "getList", "apiKey": key, "itmId": "ALL", "objL1": "ALL", "objL2": "ALL", "objL3": "", "format": "json",
         "jsonVD": "Y", "prdSe": "Y", "newEstPrdCnt": YEARS, "orgId": "133", "tblId": tbl}
    last = None
    for k in range(3):
        try:
            with urllib.request.urlopen(URL + "?" + urllib.parse.urlencode(q), timeout=90) as r:
                txt = r.read().decode("utf-8", "replace")
            d = json.loads(txt)
            if isinstance(d, dict):                    # 오류는 {"err": "..", "errMsg": ".."} 로 온다
                raise RuntimeError(f"KOSIS 오류 {d.get('err')} {d.get('errMsg')}")
            return d
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            time.sleep(4 + 4 * k)
    raise RuntimeError(f"KOSIS 응답 없음: {type(last).__name__}")


def num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse(rows):
    """KOSIS 행 → {(시도, 시군구): {연도: {"n": 인원, "pay": 총급여(만원)}}}"""
    out, items = {}, set()
    for r in rows:
        names = [(r.get(f"C{i}_NM") or "").strip() for i in range(1, 5)]
        names = [n for n in names if n and n not in ("계", "합계", "전국")]
        itm = (r.get("ITM_NM") or "").replace(" ", "")
        unit = (r.get("UNIT_NM") or "").replace(" ", "")
        v, yr = num(r.get("DT")), str(r.get("PRD_DE") or "")[:4]
        items.add(f"{itm}({unit})")
        if v is None or not yr:
            continue
        if not names:
            key = ("전국", "")
        elif len(names) == 1:
            key = (names[0], "")
        else:
            key = (names[0], " ".join(names[1:]))
        rec = out.setdefault(key, {}).setdefault(yr, {})
        if re.search(r"인원", itm):
            rec["n"] = v * (1000 if "천명" in unit else 1)
        elif re.search(r"총급여", itm):
            mul = {"백만원": 100, "억원": 10000, "천원": .1, "원": 1e-4, "만원": 1}
            rec["pay"] = v * next((m for u, m in mul.items() if u in unit), 100)
    return out, sorted(items)


def build(key, old):
    from addr_geo import AddrGeo
    ag = AddrGeo()
    doc = {"v": 1, "src": "국세청 근로소득 연말정산 신고현황(KOSIS 4.2.15 주소지 · 4.2.14 원천징수지)",
           "note": "1인당 평균 총급여(만원) = 총급여 ÷ 인원 · 귀속연도 기준", "checked": now().isoformat(timespec="seconds")}
    for kind, tbl in TABLES.items():
        try:
            rows = fetch(key, tbl)
        except Exception as e:  # noqa: BLE001
            log(f"::warning::{kind} 받지 못함: {e}")
            if old.get(kind):
                doc[kind] = old[kind]
            continue
        if os.environ.get("INCOME_PROBE"):
            for r in rows[:3]:
                log("행 예: " + json.dumps({k: v for k, v in r.items() if k not in ("TBL_NM", "ORG_ID", "TBL_ID")}, ensure_ascii=False)[:400])
            seen = []
            for r in rows:
                k = (r.get("C1"), r.get("C1_NM"))
                if k not in seen:
                    seen.append(k)
            log(f"지역 {len(seen)}개: " + ", ".join(f"{a}={b}" for a, b in seen[:70]))
            log("마지막: " + ", ".join(f"{a}={b}" for a, b in seen[-30:]))
            log("신고현황: " + ", ".join(sorted({f"{r.get('C2')}={r.get('C2_NM')}" for r in rows})))
        P, items = parse(rows)
        log(f"{kind}: 행 {len(rows)} · 항목 {items[:8]}")
        years = sorted({y for v in P.values() for y in v})[-YEARS:]
        reg, miss = {}, []
        for (sd, sg), byy in P.items():
            ser = [round(byy[y]["pay"] / byy[y]["n"]) if y in byy and byy[y].get("n") and byy[y].get("pay") else None for y in years]
            if not any(ser):
                continue
            if sd == "전국":
                reg["00"] = ser
                continue
            code = ag((sd + " " + sg).strip(), None) if sg else ag(sd, None)
            if not code:
                miss.append(sd + " " + sg)
                continue
            if sg and len(code) <= 2:                   # 시군구 이름을 못 맞춰 시도로 떨어진 것은 버린다
                miss.append(sd + " " + sg)
                continue
            reg[code] = ser
        log(f"{kind}: 연도 {years} · 지역 {len(reg)}" + (f" · 못 맞춘 이름 {len(miss)}: {miss[:6]}" if miss else ""))
        doc[kind] = {"years": years, "r": reg}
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
        log("::notice::KOSIS_API_KEY 가 없어 소득 수집을 건너뜁니다.")
        return 0
    if old.get("home") and not older(old.get("checked"), 30) and not os.environ.get("INCOME_FORCE"):
        log("소득: 30일 안에 확인함 — 건너뜀")
        return 0
    doc = build(key, old)
    if not doc.get("home") and not doc.get("work"):
        log("::warning::소득을 하나도 받지 못해 지난 파일을 둡니다.")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    log(f"저장: {OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
