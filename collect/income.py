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


SIDO_FULL = {"서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시", "광주": "광주광역시", "대전": "대전광역시",
             "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도", "강원": "강원특별자치도", "충북": "충청북도", "충남": "충청남도",
             "전북": "전북특별자치도", "전남": "전라남도", "경북": "경상북도", "경남": "경상남도", "제주": "제주특별자치도"}
PAY = ("B02", "B01")        # 과세대상근로소득(총급여)을 먼저, 없으면 급여총계


def parse(rows):
    """KOSIS 행 → {C1 코드: (시도 이름, 시군구 이름)}, {(C1, C2, 연도): {"n": 인원, "amt": 백만원}}"""
    names, val = {}, {}
    for r in rows:
        c1, nm = str(r.get("C1") or ""), (r.get("C1_NM") or "").strip()
        names[c1] = nm
        v, yr, itm = num(r.get("DT")), str(r.get("PRD_DE") or "")[:4], (r.get("ITM_NM") or "")
        if v is None or not yr:
            continue
        rec = val.setdefault((c1, str(r.get("C2") or ""), yr), {})
        if "인원" in itm:
            rec["n"] = v
        elif "금액" in itm:
            unit = (r.get("UNIT_NM") or "").replace(" ", "")
            rec["amt"] = v * {"백만원": 1, "천원": .001, "억원": 100}.get(unit, 1)
    return names, val


def avg_pay(val, c1, yr):
    for c2 in PAY:
        x = val.get((c1, c2, yr)) or {}
        if x.get("n") and x.get("amt"):
            return round(x["amt"] * 100 / x["n"]), int(x["n"])       # 백만원 → 만원
    return None, None


def build(key, old):
    from addr_geo import AddrGeo
    ag = AddrGeo()
    geo = json.loads((ROOT / "geo.json").read_text(encoding="utf-8"))
    sido_code = {g["n"]: g["c"] for g in geo if g.get("t") == "sido"}       # 지도 시도 이름은 KOSIS와 같은 약칭(서울·경기…)
    by_sido = {}
    for g in geo:
        if g.get("t") != "sido":
            by_sido.setdefault(g["c"][:2], []).append(g)
    doc = {"v": 1, "src": "국세청 근로소득 연말정산 신고현황(KOSIS 4.2.15 주소지 · 4.2.14 원천징수지)",
           "note": "1인당 평균 총급여(만원) = 과세대상 근로소득(총급여) ÷ 신고 인원 · 귀속연도 기준",
           "cols": ["연도별 1인당 평균 총급여(만원)", "마지막 해 신고 인원(명)"], "checked": now().isoformat(timespec="seconds")}
    for kind, tbl in TABLES.items():
        try:
            rows = fetch(key, tbl)
        except Exception as e:  # noqa: BLE001
            log(f"::warning::{kind} 받지 못함: {e}")
            if old.get(kind):
                doc[kind] = old[kind]
            continue
        if os.environ.get("INCOME_PROBE"):
            log("행 예: " + json.dumps(rows[0], ensure_ascii=False)[:300])
        names, val = parse(rows)
        years = sorted({k[2] for k in val})[-YEARS:]
        reg, miss = {}, []
        for c1, nm in names.items():
            ser = [avg_pay(val, c1, y)[0] for y in years]
            if not any(ser):
                continue
            cnt = avg_pay(val, c1, years[-1])[1]
            if c1 == "A00":
                reg["00"] = [ser, cnt]
                continue
            short = names.get(c1[:3], "")
            sd, sc = SIDO_FULL.get(short, ""), sido_code.get(short)
            if not sd or not sc:
                continue                                         # '기타' 등
            if len(c1) == 3:                                     # 시도
                reg[sc] = [ser, cnt]
                continue
            sg = re.sub(r"\(.*?\)", "", nm).strip()
            same = [g["c"] for g in by_sido.get(sc, []) if g.get("n") == sg]
            code = same[0] if len(same) == 1 else ag(sd + " " + sg, None)
            if code:
                reg[code] = [ser, cnt]
                continue
            kids = [g["c"] for g in by_sido.get(sc, []) if g.get("n", "").startswith(sg + " ")]
            if kids:                                             # 구가 있는 시(고양시 등)는 지도에서 구마다 같은 값
                for k in kids:
                    reg[k] = [ser, cnt]
            else:
                miss.append(sd[:2] + " " + nm)
        log(f"{kind}: 연도 {years[0]}~{years[-1]} · 지역 {len(reg)}" + (f" · 못 맞춘 이름 {len(miss)}: {miss[:10]}" if miss else "")
            + (f" · 전국 {reg['00'][0][-1]}만원" if "00" in reg else ""))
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
