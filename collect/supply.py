#!/usr/bin/env python3
"""공급 파이프라인 → data/supply.json

1) 입주 예정 — 청약홈 분양 공고의 입주예정월(MVN_PREARNGE_YM)과 공급 세대수(일반+특별, 조합원분 빠짐)
   2024년 이후 공고는 data/cheongyak_full.json 에서, 그 전(2020~2023) 공고는 청약홈 분양정보에서 따로 받아
   data/supply_cy_old.json 에 둔다(30일에 한 번 새로 받음). 무순위·잔여 공고는 뺀다.
2) 시도별 인허가(아파트)·착공·분양·준공 — 부동산원 R-ONE 월별 통계(국토부 주택건설실적통계, 신규 분양세대수)
   7일에 한 번 새로 받는다. 인허가는 '월별 누계'라 달마다 빼서 그 달 값으로 바꾼다. 착공·준공은 아파트 외 주택 포함.
3) 시군구 인구 — 행정안전부 주민등록 인구(공공데이터포털). 활용신청이 안 돼 있으면 건너뛴다. 30일에 한 번.

환경 변수
  DATA_GO_KR_KEY  공공데이터포털 키(청약홈 과거 공고·인구)   RONE_API_KEY  부동산원 키
  SUPPLY_FORCE=1  기한과 상관없이 모두 새로 받기
  SUPPLY_DATA_DIR, SUPPLY_NOW, SUPPLY_RONE_URL, SUPPLY_POP_URL, CY_API_BASE  시험용
키와 키가 들어간 주소는 출력하지 않는다.
"""
import datetime as dt
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cheongyak  # noqa: E402

DATA = Path(os.environ.get("SUPPLY_DATA_DIR") or HERE.parent / "data")
RONE_URL = os.environ.get("SUPPLY_RONE_URL") or "https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do"
POP_URL = os.environ.get("SUPPLY_POP_URL") or "https://apis.data.go.kr/1741000/stdgPpltnHhStus/selectStdgPpltnHhStus"
FORCE = os.environ.get("SUPPLY_FORCE") == "1"
KST = dt.timezone(dt.timedelta(hours=9))
OLD_SINCE = "2020-01-01"
OLD_V = 2                     # 시공사 분류 규칙이 바뀌면 올린다(과거 공고를 새 규칙으로 다시 받게) — 2: 자이르네는 GS건설에서 뺌
START = "201501"
SIDO = {"서울": "11", "부산": "21", "대구": "22", "인천": "23", "광주": "24", "대전": "25", "울산": "26", "세종": "29",
        "경기": "31", "강원": "32", "충북": "33", "충남": "34", "전북": "35", "전남": "36", "경북": "37", "경남": "38", "제주": "39"}
# R-ONE 표: (표 번호, 쓸 분류 이름 끝, 누계 여부)
TABLES = {
    "permit": ("T235263129553687", "아파트", True),     # 주택건설 인허가실적(아파트, 월별 누계)
    "start": ("T233033129823134", "총계", False),       # 주택 착공실적(월계)
    "sale": ("T244633134461863", "", False),            # 신규 분양세대수(월)
    "done": ("T237273130004614", "총계", False),        # 주택 준공(사용검사)실적(월계)
}
# 주민등록 인구 조회에 쓰는 법정동 시도 코드(10자리) — 강원·전북은 특별자치도 코드, 광주·전남은 전남광주통합특별시(12) 한 번에.
# 세종은 시군구가 없어 시도(lv=1) 합계를 쓴다.
POP_SIDO = {"11": "1100000000", "21": "2600000000", "22": "2700000000", "23": "2800000000", "24": "1200000000",
            "25": "3000000000", "26": "3100000000", "29": "3600000000", "31": "4100000000", "32": "5100000000",
            "33": "4300000000", "34": "4400000000", "35": "5200000000", "36": "1200000000", "37": "4700000000",
            "38": "4800000000", "39": "5000000000"}
POP_SIDO_ONLY = {"29": "세종특별자치시"}


def log(m):
    print(m, flush=True)


def now():
    s = os.environ.get("SUPPLY_NOW")
    return dt.datetime.fromisoformat(s) if s else dt.datetime.now(KST)


def older(stamp, days):
    if FORCE or not stamp:
        return True
    try:
        t = dt.datetime.fromisoformat(stamp)
    except ValueError:
        return True
    if t.tzinfo is None:
        t = t.replace(tzinfo=KST)
    n = now()
    if n.tzinfo is None:
        n = n.replace(tzinfo=KST)
    return (n - t).days >= days


def load(name):
    p = DATA / name
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}


def save(name, doc):
    (DATA / name).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def ym_ok(s):
    s = re.sub(r"\D", "", str(s or ""))[:6]
    return s if len(s) == 6 and "2000" <= s[:4] <= "2040" and "01" <= s[4:] <= "12" else None


# ── 1) 청약홈 과거 공고 ────────────────────────────────────────────────────
def old_sites(key, until):
    old = load("supply_cy_old.json")
    if old.get("apt") is not None and old.get("until") == until and old.get("v") == OLD_V and not older(old.get("checked"), 30):
        return old["apt"]
    if not key:
        log("공공데이터포털 키가 없어 청약홈 과거 공고는 지난 파일을 씁니다.")
        return old.get("apt") or []
    log(f"청약홈 과거 공고 받기 · {OLD_SINCE} ~ {until} 전")
    rows = cheongyak.fetch(cheongyak.DETAIL + "getAPTLttotPblancDetail", key,
                           {"cond[RCRIT_PBLANC_DE::GTE]": OLD_SINCE, "cond[RCRIT_PBLANC_DE::LT]": until})
    try:
        from addr_geo import AddrGeo
        ag = AddrGeo()
    except Exception as e:  # noqa: BLE001  지도 파일이 없을 때(시험)
        log("시군구 코드 붙이기 건너뜀: " + type(e).__name__)
        ag = None
    out = []
    for d in rows:
        r = cheongyak.base_record(d)
        if not r["id"] or r["minor"]:
            continue
        out.append({"id": r["id"], "pbl": r["pbl"], "name": r["name"], "sido": r["sido"], "units": r["units"],
                    "movein": r["movein"], "kind": r["kind"], "rent": r["rent"], "top10": r["top10"],
                    "notice": r["notice"], "geo": ag(r["addr"], r["sido"]) if ag else None})
    save("supply_cy_old.json", {"v": OLD_V, "checked": now().isoformat(timespec="seconds"), "since": OLD_SINCE, "until": until,
                                "note": "청약홈 분양 공고(입주 예정 계산용, 무순위·잔여 뺌)", "apt": out})
    log(f"  과거 공고 {len(rows)}건 중 {len(out)}곳 저장")
    return out


def movein_sites(key):
    full = load("cheongyak_full.json")
    since = full.get("since") or cheongyak.SINCE_DEFAULT
    cur = [a for a in full.get("apt") or [] if not a.get("minor")]
    try:
        old = old_sites(key, since)
    except SystemExit as e:  # 청약홈 응답 문제 — 지난 파일로
        log(f"::warning::청약홈 과거 공고를 받지 못해 지난 파일을 씁니다 ({e})")
        old = load("supply_cy_old.json").get("apt") or []
    seen, sites = set(), []
    for a in cur + old:
        m, u = ym_ok(a.get("movein")), a.get("units") or 0
        if not a.get("id") or a["id"] in seen or not m or u <= 0:
            continue
        seen.add(a["id"])
        row = [a["id"], (a.get("name") or "").strip(), a.get("geo") or "", u, m,
               1 if a.get("kind") == "국민" else 0, (a.get("top10") or [""])[0]]
        if a.get("pbl") and a["pbl"] != a["id"]:
            row.append(a["pbl"])
        sites.append(row)
    sites.sort(key=lambda r: (r[4], r[0]))
    nogeo = sum(1 for r in sites if not r[2])
    log(f"입주 예정 단지 {len(sites)}곳 (시군구 못 찾음 {nogeo}) · 입주 {sites[0][4] if sites else '-'} ~ {sites[-1][4] if sites else '-'}")
    return sites


# ── 2) 부동산원 공급 단계 ───────────────────────────────────────────────────
def rone(key, **q):
    q = {"KEY": key, "Type": "json", "pSize": 1000, **q}
    u = RONE_URL + "?" + urllib.parse.urlencode(q)
    err = ""
    for w in (0, 3, 8):
        time.sleep(w)
        try:
            d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}),
                                                  timeout=60).read().decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001  키가 담긴 주소는 찍지 않는다
            err = type(e).__name__
            continue
        for k, v in d.items():
            if isinstance(v, list) and len(v) > 1 and isinstance(v[1], dict) and "row" in v[1]:
                return v[1]["row"]
        code = (d.get("RESULT") or {}).get("CODE", "")
        if code == "INFO-200":
            return []
        err = code or "빈 응답"
    raise RuntimeError(err)


def sido_of(fullnm, tail):
    parts = [p.strip() for p in (fullnm or "").split(">")]
    if tail:
        if len(parts) != 2 or parts[1] != tail:
            return None
        name = parts[0]
    else:
        name = parts[-1]
    if name == "전국":
        return "00"
    return SIDO.get(name)


def month_list(a, b):
    out, y, m = [], int(a[:4]), int(a[4:])
    while f"{y}{m:02d}" <= b:
        out.append(f"{y}{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def pipeline(key, old):
    if not key:
        log("부동산원 키가 없어 공급 단계는 지난 값을 씁니다.")
        return old
    if old and not older(old.get("checked"), 7):
        return old
    t0 = time.time()
    raw = {}           # stage -> code -> {ym: val}
    asof = {}
    for st, (sid, tail, cum) in TABLES.items():
        it = rone_items(key, sid)
        pick = {}
        for x in it:
            c = sido_of(x.get("ITM_FULLNM"), tail)
            if c and c not in pick:
                pick[c] = x["ITM_ID"]
        got = raw.setdefault(st, {})
        for c, cls in pick.items():
            try:
                rows = rone(key, STATBL_ID=sid, DTACYCLE_CD="MM", CLS_ID=cls, START_WRTTIME=START)
            except RuntimeError as e:
                log(f"  {st} {c} 받지 못함 ({e})")
                continue
            v = {r["WRTTIME_IDTFR_ID"]: r.get("DTA_VAL") for r in rows if str(r.get("CLS_ID")) == str(cls)}
            if cum:  # 월별 누계 → 그 달 값
                v2 = {}
                for ym in sorted(v):
                    prev = f"{ym[:4]}{int(ym[4:]) - 1:02d}"
                    if ym[4:] == "01":
                        v2[ym] = v[ym]
                    elif prev in v and v[ym] is not None and v[prev] is not None:
                        v2[ym] = v[ym] - v[prev]
                    else:
                        v2[ym] = None
                v = v2
            got[c] = v
        asof[st] = max((ym for c in got.values() for ym, x in c.items() if x is not None), default=None)
        log(f"  {st}: 시도 {len(got)}곳 · 마지막 달 {asof[st]}")
    last = max((a for a in asof.values() if a), default=None)
    if not last:
        log("::warning::부동산원 공급 자료를 받지 못해 지난 값을 씁니다.")
        return old
    months = month_list(START, last)
    ser = {st: {c: [v.get(ym) for ym in months] for c, v in cs.items()} for st, cs in raw.items()}
    log(f"공급 단계 받음 · {months[0]}~{months[-1]} · {time.time() - t0:.0f}초")
    return {"checked": now().isoformat(timespec="seconds"), "months": months, "asof": asof, "s": ser}


def rone_items(key, sid):
    u = RONE_URL.replace("SttsApiTblData", "SttsApiTblItm") + "?" + urllib.parse.urlencode(
        {"KEY": key, "Type": "json", "STATBL_ID": sid, "pSize": 1000})
    err = ""
    for w in (0, 3, 8):
        time.sleep(w)
        try:
            d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}),
                                                  timeout=60).read().decode("utf-8", "replace"))
            body = d.get("SttsApiTblItm")
            return body[1]["row"] if body else []
        except Exception as e:  # noqa: BLE001
            err = type(e).__name__
    raise RuntimeError(err)


# ── 3) 시군구 인구 ─────────────────────────────────────────────────────────
def items_of(d):
    """응답 모양이 조금 달라도 행 목록을 찾는다."""
    if isinstance(d, list):
        return d if d and isinstance(d[0], dict) and any(isinstance(v, (str, int)) for v in d[0].values()) else \
            next((x for x in (items_of(v) for v in d) if x), [])
    if isinstance(d, dict):
        for k in ("item", "items", "row", "data"):
            v = d.get(k)
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return v
            if isinstance(v, dict) and k == "item":
                return [v]
        for v in d.values():
            x = items_of(v)
            if x:
                return x
    return []


def pick_key(row, *needles, avoid=()):
    for k in row:
        lk = k.lower()
        if all(n in lk for n in needles) and not any(a in lk for a in avoid):
            return k
    return None


POP_BUDGET = int(os.environ.get("POP_BUDGET") or 240)   # 인구 받기에 쓰는 최대 초


def population(key, old):
    if not key:
        return old
    fresh = old and old.get("pop") and not older(old.get("checked"), 30)
    gone = [sc for sc in POP_SIDO if fresh and not any(str(k).startswith(sc) for k in old["pop"])]   # 값이 하나도 없는 시도
    if fresh and not old.get("fail") and not gone:
        return old
    todo = {k: v for k, v in POP_SIDO.items() if not fresh or k in (old.get("fail") or []) or k in gone}   # 지난번에 못 받은 시도만 다시
    n = now()
    ym = f"{n.year}{n.month:02d}"
    ym = month_list("200001", ym)[-3]          # 두 달 전(집계가 늦게 올라올 수 있음)
    try:
        from addr_geo import AddrGeo
        ag = AddrGeo()
    except Exception as e:  # noqa: BLE001
        log("인구: 지도 파일이 없어 건너뜀 " + type(e).__name__)
        return old
    pop, miss, first, fail = (dict(old["pop"]) if fresh else {}), [], True, []
    if fresh:
        ym = old.get("ym") or ym
    t_end, asked = time.monotonic() + POP_BUDGET, set()
    for sc, stdg in todo.items():
        if stdg in asked:                            # 광주·전남은 통합특별시 한 번으로 둘 다 받는다
            continue
        asked.add(stdg)
        if time.monotonic() > t_end:                 # 느린 날에 단계 전체가 시간 초과로 끊겨 아무것도 못 남기지 않도록
            fail.append(sc)
            continue
        q = {"serviceKey": key, "stdgCd": stdg, "srchFrYm": ym, "srchToYm": ym, "lv": 1 if sc in POP_SIDO_ONLY else 2, "regSeCd": 1,
             "type": "JSON", "numOfRows": 100, "pageNo": 1}
        try:
            d = None
            for k in range(2):                       # 가끔 연결이 끊긴다 — 두 번까지(나머지는 다음 실행에서)
                try:
                    r = urllib.request.urlopen(POP_URL + "?" + urllib.parse.urlencode(q), timeout=25)
                    d = json.loads(r.read().decode("utf-8", "replace"))
                    break
                except (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException) as e2:
                    if isinstance(e2, urllib.error.HTTPError) or k == 1 or time.monotonic() > t_end:
                        raise
                    time.sleep(3)
        except urllib.error.HTTPError as e:
            body = e.read()[:400].decode("utf-8", "replace")
            if "NOT_REGISTERED" in body or e.code in (401, 403):
                log("인구: 공공데이터포털에서 '행정안전부_법정동별(행정동 통반단위) 주민등록 인구 및 세대현황' 활용신청이 "
                    "아직 안 돼 있어 건너뜁니다.")
                return old
            log(f"인구: {sc} HTTP {e.code}")
            continue
        except Exception as e:  # noqa: BLE001
            log(f"인구: {sc} 응답 없음 {type(e).__name__}")
            fail.append(sc)
            continue
        rows = items_of(d)
        if first:
            log("인구 응답 열: " + ", ".join(list(rows[0].keys())[:20]) if rows else "인구 응답에 행이 없음: " + json.dumps(d, ensure_ascii=False)[:300])
            first = False
        got = []
        for x in rows:
            kp = pick_key(x, "tot", avoid=("hh",)) or pick_key(x, "ppltn") or pick_key(x, "nmpr")
            ks = pick_key(x, "sgg", "nm") or pick_key(x, "signgu")
            kc = pick_key(x, "ctpv", "nm") or pick_key(x, "sido")
            if not kp or not ks:
                continue
            try:
                v = int(str(x[kp]).replace(",", ""))
            except ValueError:
                continue
            sido_nm, sgg_nm = (x.get(kc) or "") if kc else "", (x.get(ks) or "").strip()
            if sgg_nm:
                got.append((sido_nm, sgg_nm, v))
        if sc in POP_SIDO_ONLY and not got:          # 세종: 시도 합계 한 줄
            for x in rows:
                kp = pick_key(x, "tot", avoid=("hh",)) or pick_key(x, "ppltn") or pick_key(x, "nmpr")
                try:
                    got = [(POP_SIDO_ONLY[sc], "", int(str(x[kp]).replace(",", "")))] if kp else []
                except ValueError:
                    got = []
                if got:
                    break
        names = {g[1] for g in got}
        for sido_nm, sgg_nm, v in got:
            if any(n.startswith(sgg_nm + " ") for n in names):   # 구가 따로 있는 시의 합계 줄은 겹치므로 뺀다
                continue
            code = ag((sido_nm + " " + sgg_nm).strip(), None)
            if not code:
                miss.append(sgg_nm)
                continue
            pop[code] = pop.get(code, 0) + v
    if not pop:
        log("인구: 받은 값이 없어 지난 값을 씁니다.")
        return old
    log(f"인구 {ym} · 시군구 {len(pop)}곳" + (f" · 못 맞춘 이름 {len(miss)}: {miss[:8]}" if miss else "") + (f" · 다음에 다시 받을 시도 {fail}" if fail else ""))
    out = {"checked": (old.get("checked") if fresh else now().isoformat(timespec="seconds")), "ym": ym, "pop": pop}
    if fail:
        out["fail"] = fail
    return out


def main():
    dkey = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
    if "%" in dkey:
        dkey = urllib.parse.unquote(dkey)
    rkey = (os.environ.get("RONE_API_KEY") or "").strip()
    prev = load("supply.json")
    doc = {"v": 1, "asof": now().isoformat(timespec="seconds"),
           "note": "입주 예정: 청약홈 분양 공고의 입주예정월·공급 세대수(일반+특별, 조합원분 빠짐, 2020년 이후 공고). "
                   "공급 단계: 부동산원 R-ONE(국토부 주택건설실적통계·신규 분양세대수) 시도 월별, 인허가는 아파트, 착공·준공은 주택 전체.",
           "mvCols": ["id", "name", "geo", "units", "movein", "public", "top10", "pbl"]}
    try:
        doc["mv"] = movein_sites(dkey)
    except Exception as e:  # noqa: BLE001
        log(f"::warning::입주 예정 만들기 실패 {type(e).__name__}: {e}")
        doc["mv"] = prev.get("mv") or []
    try:
        doc["pipe"] = pipeline(rkey, prev.get("pipe"))
    except Exception as e:  # noqa: BLE001
        log(f"::warning::공급 단계 받기 실패 {type(e).__name__}")
        doc["pipe"] = prev.get("pipe")
    try:
        doc["pop"] = population(dkey, prev.get("pop"))
    except Exception as e:  # noqa: BLE001
        log(f"::warning::인구 받기 실패 {type(e).__name__}")
        doc["pop"] = prev.get("pop")
    same = {k: v for k, v in prev.items() if k != "asof"} == {k: v for k, v in doc.items() if k != "asof"}
    if same:
        log("supply.json 바뀐 것 없음")
        return
    save("supply.json", doc)
    log("supply.json 저장")


if __name__ == "__main__":
    main()
