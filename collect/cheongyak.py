#!/usr/bin/env python3
"""청약홈(한국부동산원) 분양정보·경쟁률 수집 → data/cheongyak.json

공공데이터포털에서 아래 두 서비스의 활용신청이 되어 있어야 한다(키는 하나를 같이 쓴다).
  - 한국부동산원_청약홈 분양정보 조회 서비스
  - 한국부동산원_청약홈 청약접수 경쟁률 및 특별공급 신청현황 조회 서비스

환경 변수
  DATA_GO_KR_KEY  공공데이터포털 인증키(Encoding·Decoding 어느 쪽이든 됨). 없으면 아무것도 하지 않고 끝난다.
  SINCE           모집공고일 시작(YYYY-MM-DD). 비우면 SINCE_DEFAULT.
  CY_BUDGET_MIN   한 번 실행에서 자료를 받는 데 쓸 시간(분). 넘으면 받은 데까지 저장하고 다음 실행에서 이어 받는다.
  CY_API_BASE, CY_PER_PAGE   시험용(collect/test_cheongyak.py). 평소에는 쓰지 않는다.

키와 키가 들어간 주소는 어디에도 출력하지 않는다.
"""
import datetime as dt
import json
import os
import re
import signal
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from builders import TOP10_NAMES, classify  # noqa: E402

SINCE_DEFAULT = "2024-01-01"
REFRESH_DAYS = 45          # 접수가 끝난 지 이 기간 안이면 경쟁률을 다시 받는다(청약홈 수치가 나중에 바뀔 수 있음)
EMPTY_AFTER_DAYS = 3       # 접수가 끝나고 이 기간이 지나도 경쟁률이 없으면 '비어 있음'으로 표시
PER_PAGE = int(os.environ.get("CY_PER_PAGE", "1000"))
PAUSE = 0.05
BUDGET_MIN = float(os.environ.get("CY_BUDGET_MIN", "45"))
BULK_OVER = int(os.environ.get("CY_BULK_OVER", "40"))   # 받을 단지가 이보다 많으면 단지별로 묻지 않고 표 전체를 받는다

BASE = os.environ.get("CY_API_BASE", "https://api.odcloud.kr/api").rstrip("/")
DETAIL = BASE + "/ApplyhomeInfoDetailSvc/v1/"
CMPET = BASE + "/ApplyhomeInfoCmpetRtSvc/v1/"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "cheongyak.json"           # 화면이 읽는 가벼운 파일
FULL_NAME = "cheongyak_full.json"                 # 주택형·순위별 경쟁률까지 담은 전체(다음 수집의 바탕)
# 처음 분양이 아닌 공고(조합원 취소분, 보류지, 회차 물량, 잔여세대). 건설사 집계에서는 뺀다.
MINOR = re.compile(r"보류지|조합원\s*취소|조합원\s*자격\s*상실|계약\s*취소|취소분|잔여|\d+\s*회차|임의공급")
KST = dt.timezone(dt.timedelta(hours=9))

calls = 0


def log(msg):
    print(msg, flush=True)


def get_key():
    k = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
    if "%" in k:                       # Encoding 키를 넣은 경우
        k = urllib.parse.unquote(k)
    return k


def fetch(url, key, cond=None):
    """한 오퍼레이션의 모든 쪽을 받아 행 목록으로 돌려준다."""
    global calls
    rows, page = [], 1
    op = url.rsplit("/", 1)[-1]
    while True:
        params = {"page": page, "perPage": PER_PAGE, "returnType": "JSON", "serviceKey": key}
        params.update(cond or {})
        full = url + "?" + urllib.parse.urlencode(params)
        body = None
        for attempt in range(4):
            try:
                calls += 1
                t0 = time.monotonic()
                req = urllib.request.Request(full, headers={"Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=40) as r:
                    buf = bytearray()
                    while True:                       # 조금씩 오는 응답이 끝없이 이어지지 않게 전체 시간도 잰다
                        chunk = r.read(65536)
                        if not chunk:
                            break
                        buf += chunk
                        if time.monotonic() - t0 > 120:
                            raise TimeoutError("응답이 120초를 넘김")
                body = json.loads(buf.decode("utf-8"))
                if time.monotonic() - t0 > 15:
                    log(f"  (느린 응답) {op} {page}쪽 {time.monotonic() - t0:.0f}초")
                break
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise SystemExit(
                        f"::error::{op}: 인증 거부({e.code}). 키가 맞는지, 이 서비스의 활용신청이 승인됐는지 확인하세요.")
                if attempt == 3:
                    raise SystemExit(f"::error::{op}: HTTP {e.code} 가 계속됩니다.")
            except (urllib.error.URLError, TimeoutError, ValueError) as e:
                if attempt == 3:
                    raise SystemExit(f"::error::{op}: 응답을 받지 못했습니다({type(e).__name__}).")
            time.sleep(1.5 * (attempt + 1))
        data = body.get("data") or []
        rows.extend(data)
        match = body.get("matchCount") or body.get("totalCount") or 0
        if not data or len(rows) >= match:
            return rows
        page += 1
        time.sleep(PAUSE)


# ── 값 정리 ────────────────────────────────────────────────────────────────
def to_int(v):
    if v is None:
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    s = re.sub(r"[^\d-]", "", str(v))
    try:
        return int(s) if s not in ("", "-") else 0
    except ValueError:
        return 0


def to_num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def to_date(v):
    """'2026-03-08' 또는 '20260308' → '2026-03-08'. 아니면 None."""
    s = re.sub(r"[^\d]", "", str(v or ""))
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else None


def area_of(house_ty):
    m = re.match(r"\s*0*(\d+(?:\.\d+)?)", str(house_ty or ""))
    return float(m.group(1)) if m else None


def band_of(area):
    """면적대: 소형(60㎡ 이하) / 중소형(60~85㎡) / 대형(85㎡ 초과)."""
    if area is None:
        return None
    return "s" if area <= 60 else ("m" if area <= 85 else "l")


def norm_name(s):
    s = re.sub(r"\([^)]*\)", "", str(s or ""))
    s = re.sub(r"무순위|임의공급|잔여세대|사후|사전|계약취소주택|취소후재공급|\d+차", "", s)
    return re.sub(r"[\s\-·,.]", "", s)


# ── 단지 한 곳 정리 ────────────────────────────────────────────────────────
def base_record(d):
    cls = classify(d.get("CNSTRCT_ENTRPS_NM"), d.get("HOUSE_NM"))
    return {
        "id": str(d.get("HOUSE_MANAGE_NO") or ""),
        "pbl": str(d.get("PBLANC_NO") or ""),
        "name": (d.get("HOUSE_NM") or "").strip(),
        "minor": bool(MINOR.search(d.get("HOUSE_NM") or "")),
        "sido": d.get("SUBSCRPT_AREA_CODE_NM"),
        "addr": d.get("HSSPLY_ADRES"),
        "zip": d.get("HSSPLY_ZIP"),
        "units": to_int(d.get("TOT_SUPLY_HSHLDCO")),
        "notice": to_date(d.get("RCRIT_PBLANC_DE")),
        "rcept": [to_date(d.get("RCEPT_BGNDE")), to_date(d.get("RCEPT_ENDDE"))],
        # 특별공급 · 1순위(해당지역) · 2순위(해당지역) 접수일 — 보고서 빌더의 일정 칸에 쓴다
        "days": [to_date(d.get("SPSPLY_RCEPT_BGNDE")), to_date(d.get("GNRL_RNK1_CRSPAREA_RCPTDE")),
                 to_date(d.get("GNRL_RNK2_CRSPAREA_RCPTDE"))],
        "win": to_date(d.get("PRZWNER_PRESNATN_DE")),
        "contract": [to_date(d.get("CNTRCT_CNCLS_BGNDE")), to_date(d.get("CNTRCT_CNCLS_ENDDE"))],
        "movein": d.get("MVN_PREARNGE_YM"),
        "secd": d.get("HOUSE_SECD_NM"),
        "kind": d.get("HOUSE_DTL_SECD_NM"),
        "rent": d.get("RENT_SECD_NM"),
        "builder": (d.get("CNSTRCT_ENTRPS_NM") or "").strip(),
        "developer": (d.get("BSNS_MBY_NM") or "").strip(),
        "top10": cls["top10"],
        "consortium": cls["consortium"],
        "capped": d.get("PARCPRC_ULS_AT") == "Y",
        "redev": d.get("IMPRMN_BSNS_AT") == "Y",
        "url": d.get("PBLANC_URL"),
    }


def tidy_types(rows):
    out = []
    for r in rows:
        ar = area_of(r.get("HOUSE_TY"))
        out.append({
            "ty": (r.get("HOUSE_TY") or "").strip(), "ar": ar, "band": band_of(ar),
            "supAr": to_num(r.get("SUPLY_AR")),
            "gen": to_int(r.get("SUPLY_HSHLDCO")), "sp": to_int(r.get("SPSPLY_HSHLDCO")),
            "price": to_int(r.get("LTTOT_TOP_AMOUNT")) or None,       # 만원, 주택형 최고가
        })
    return sorted(out, key=lambda t: (t["ar"] or 0, t["ty"]))


def tidy_cmpet(rows):
    out = []
    for r in rows:
        out.append({
            "ty": (r.get("HOUSE_TY") or "").strip(), "rank": to_int(r.get("SUBSCRPT_RANK_CODE")),
            "res": r.get("RESIDE_SECD"), "resNm": r.get("RESIDE_SENM"),
            "units": to_int(r.get("SUPLY_HSHLDCO")), "req": to_int(r.get("REQ_CNT")),
            "rate": (str(r.get("CMPET_RATE")).strip() if r.get("CMPET_RATE") is not None else None),
        })
    return out


def tidy_score(rows):
    return [{"ty": (r.get("HOUSE_TY") or "").strip(), "res": r.get("RESIDE_SECD"),
             "low": to_num(r.get("LWET_SCORE")), "top": to_num(r.get("TOP_SCORE")),
             "avg": to_num(r.get("AVRG_SCORE"))} for r in rows]


def tidy_special(rows):
    out = []
    for r in rows:
        req = sum(to_int(v) for k, v in r.items() if k.endswith("_CNT"))
        out.append({"ty": (r.get("HOUSE_TY") or "").strip(), "units": to_int(r.get("SPSPLY_HSHLDCO")),
                    "req": req, "result": r.get("SUBSCRPT_RESULT_NM")})
    return out


def summarize(rec, today):
    """단지 한 곳의 요약 숫자와 경쟁률 상태."""
    types = rec.get("types") or []
    cmpet = rec.get("cmpet") or []
    per = {}
    for c in cmpet:
        t = per.setdefault(c["ty"], {"units": 0, "r1": 0, "r2": 0})
        t["units"] = max(t["units"], c["units"])
        if c["rank"] == 1:
            t["r1"] += c["req"]
        elif c["rank"] == 2:
            t["r2"] += c["req"]
    gen = sum(t["units"] for t in per.values()) or sum(t["gen"] for t in types)
    r1 = sum(t["r1"] for t in per.values())
    r2 = sum(t["r2"] for t in per.values())
    bands = {}
    for ty, t in per.items():
        b = band_of(area_of(ty)) or "?"
        x = bands.setdefault(b, {"units": 0, "r1": 0, "r2": 0})
        for k in x:
            x[k] += t[k]
    t84 = [t for t in types if t["ar"] and 84 <= t["ar"] < 85 and t["price"]]
    w = sum(max(t["gen"] + t["sp"], 1) for t in t84)
    sp = rec.get("special") or []
    scores = [s["low"] for s in (rec.get("score") or []) if s["low"]]      # 0점은 가점 경쟁이 없었던 주택형이라 뺀다
    end = rec["rcept"][1]
    if cmpet:
        status = "ok"
    elif end and end < (today - dt.timedelta(days=EMPTY_AFTER_DAYS)).isoformat():
        # 민영: 접수는 끝났는데 경쟁률이 비어 있음 → 화면에 표시해 청약홈에서 확인
        # 국민(공공분양·신혼희망타운): 청약홈에서 접수하지 않은 단지는 이 API에 경쟁률이 없다
        status = "na" if rec.get("kind") == "국민" else "empty"
    else:
        status = "pending"
    rec["sum"] = {
        "gen": gen, "r1": r1, "r2": r2,
        "r1Rate": round(r1 / gen, 2) if gen and cmpet else None,
        "rate": round((r1 + r2) / gen, 2) if gen and cmpet else None,
        "types": len(per),
        "r1Closed": sum(1 for t in per.values() if t["units"] and t["r1"] >= t["units"]),
        "short": sum(1 for t in per.values() if t["units"] and t["r1"] + t["r2"] < t["units"]),
        # 미달 세대: 주택형마다 공급보다 1·2순위 접수가 모자란 만큼. 규제지역 여부와 상관없이 모든 현장에 공개되는 숫자
        "shortUnits": sum(max(0, t["units"] - t["r1"] - t["r2"]) for t in per.values() if t["units"]),
        "bands": bands,
        "p84": round(sum(t["price"] * max(t["gen"] + t["sp"], 1) for t in t84) / w) if t84 else None,
        "spUnits": sum(s["units"] for s in sp), "spReq": sum(s["req"] for s in sp),
        "scoreLow": min(scores) if scores else None,
    }
    rec["status"] = status
    return rec


def needs_results(rec, old, today):
    """경쟁률·가점·특공을 (다시) 받아야 하는지."""
    bgn, end = rec["rcept"]
    if not bgn or bgn > today.isoformat():
        return False                                  # 아직 접수 전
    if not old or not old.get("cmpet"):
        return True
    return bool(end and end >= (today - dt.timedelta(days=REFRESH_DAYS)).isoformat())


def tidy_notice(d, kind):
    return {
        "id": str(d.get("HOUSE_MANAGE_NO") or ""), "kind": d.get("HOUSE_SECD_NM") or kind,
        "name": (d.get("HOUSE_NM") or "").strip(),
        "secd": d.get("HOUSE_SECD_NM"), "sido": d.get("SUBSCRPT_AREA_CODE_NM"), "addr": d.get("HSSPLY_ADRES"),
        "units": to_int(d.get("TOT_SUPLY_HSHLDCO")), "notice": to_date(d.get("RCRIT_PBLANC_DE")),
        "win": to_date(d.get("PRZWNER_PRESNATN_DE")), "developer": (d.get("BSNS_MBY_NM") or "").strip(),
        "url": d.get("PBLANC_URL"),
    }


def attach_renotices(apts, notices):
    """무순위·임의공급 공고를 이름으로 원래 단지에 잇는다(이름이 다르게 적힌 공고는 이어지지 않는다)."""
    index = {}
    for a in apts:
        a["re"] = []
        k = norm_name(a["name"])
        if len(k) >= 4:
            index.setdefault(k, []).append(a)
    linked = 0
    for n in notices:
        k = norm_name(n["name"])
        cands = index.get(k) or [a for key, lst in index.items() if key in k for a in lst]
        cands = [a for a in cands if (a["notice"] or "") <= (n["notice"] or "9")]
        if not cands:
            n["apt"] = None
            continue
        a = max(cands, key=lambda x: (not x["minor"], x["notice"] or ""))     # 취소분 공고보다 처음 분양 공고에 잇는다
        n["apt"] = a["id"]
        a["re"].append({"kind": n["kind"], "notice": n["notice"], "units": n["units"], "id": n["id"]})
        linked += 1
    return linked


def builder_table(apts):
    rows = []
    for name in TOP10_NAMES:
        mine = [a for a in apts if name in a["top10"] and a["status"] == "ok"
                and a["kind"] == "민영" and not a["minor"]]
        gen = sum(a["sum"]["gen"] for a in mine)
        r1 = sum(a["sum"]["r1"] for a in mine)
        su = sum(a["sum"].get("shortUnits", 0) for a in mine)
        rows.append({
            "name": name, "sites": len(mine), "gen": gen, "r1": r1,
            "r1Rate": round(r1 / gen, 2) if gen else None,
            "short": sum(1 for a in mine if a["sum"]["short"]),
            "shortUnits": su, "shortRate": round(su / gen * 100, 2) if gen else None,
            "consortium": sum(1 for a in mine if a["consortium"]),
        })
    return rows


def _too_long(signum, frame):
    raise SystemExit("::error::수집이 정해진 시간을 크게 넘겨 멈춥니다. API 응답이 멈춘 것으로 보입니다.")


def main():
    socket.setdefaulttimeout(40)
    if hasattr(signal, "SIGALRM"):                    # 어디서든 멈춰 있으면 작업 전체 제한 시간 전에 스스로 끝낸다
        signal.signal(signal.SIGALRM, _too_long)
        signal.alarm(int((max(BUDGET_MIN, 0) + 10) * 60))
    key = get_key()
    if not key:
        log("::warning::DATA_GO_KR_KEY 가 없어 수집을 건너뜁니다. 저장소 Settings → Secrets and variables → Actions 에 등록하세요.")
        return 0
    today = dt.datetime.now(KST).date()
    since = (os.environ.get("SINCE") or "").strip() or SINCE_DEFAULT
    if not to_date(since):
        raise SystemExit("::error::SINCE 는 YYYY-MM-DD 형식이어야 합니다.")

    full_path = OUT.parent / FULL_NAME
    old = {}
    for src in (full_path, OUT):                      # 전체 파일이 없으면(예전 형식) 화면용 파일에서 읽는다
        if src.exists():
            try:
                old = {a["id"]: a for a in json.loads(src.read_text(encoding="utf-8")).get("apt", [])}
                break
            except (ValueError, KeyError):
                old = {}

    log(f"모집공고일 {since} 이후 APT 분양 공고를 받습니다.")
    details = fetch(DETAIL + "getAPTLttotPblancDetail", key, {"cond[RCRIT_PBLANC_DE::GTE]": since})
    log(f"  공고 {len(details)}건")

    # 최근 공고부터 받는다. 시간이 모자라면 오래된 공고는 다음 실행에서 이어 받는다.
    details.sort(key=lambda d: str(d.get("RCRIT_PBLANC_DE") or ""), reverse=True)
    recs = [r for r in (base_record(d) for d in details) if r["id"]]
    need_types = [r["id"] for r in recs if not (old.get(r["id"]) or {}).get("types")]
    want_res = {r["id"] for r in recs if needs_results(r, old.get(r["id"]), today)}

    def whole(url):
        """표 전체를 받아 주택관리번호별로 묶는다(단지가 많을 때 호출 수를 크게 줄인다)."""
        by = {}
        for row in fetch(url, key):
            by.setdefault(str(row.get("HOUSE_MANAGE_NO") or ""), []).append(row)
        return by

    bulk_t = bulk_r = None
    if len(need_types) > BULK_OVER:
        log(f"  주택형을 받을 단지가 {len(need_types)}곳이라 표 전체를 받습니다.")
        bulk_t = whole(DETAIL + "getAPTLttotPblancMdl")
    if len(want_res) > BULK_OVER:
        log(f"  경쟁률을 받을 단지가 {len(want_res)}곳이라 표 전체를 받습니다.")
        bulk_r = (whole(CMPET + "getAPTLttotPblancCmpet"), whole(CMPET + "getAptLttotPblancScore"),
                  whole(CMPET + "getAPTSpsplyReqstStus"))
        log(f"  표 전체 받기 끝 · 호출 {calls}회")

    apts, refreshed, todo, started = [], 0, 0, time.monotonic()
    for i, rec in enumerate(recs):
        prev = old.get(rec["id"])
        cond = {"cond[HOUSE_MANAGE_NO::EQ]": rec["id"]}
        over = time.monotonic() - started > BUDGET_MIN * 60
        if prev and prev.get("types"):
            rec["types"] = prev["types"]
        elif bulk_t is not None:
            rec["types"] = tidy_types(bulk_t.get(rec["id"], []))
        elif over:
            rec["types"] = []
        else:
            rec["types"] = tidy_types(fetch(DETAIL + "getAPTLttotPblancMdl", key, cond))
            time.sleep(PAUSE)
        want = rec["id"] in want_res
        if want and bulk_r is not None:
            rec["cmpet"] = tidy_cmpet(bulk_r[0].get(rec["id"], []))
            rec["score"] = tidy_score(bulk_r[1].get(rec["id"], []))
            rec["special"] = tidy_special(bulk_r[2].get(rec["id"], []))
            refreshed += 1
        elif want and not over:
            rec["cmpet"] = tidy_cmpet(fetch(CMPET + "getAPTLttotPblancCmpet", key, cond))
            rec["score"] = tidy_score(fetch(CMPET + "getAptLttotPblancScore", key, cond))
            rec["special"] = tidy_special(fetch(CMPET + "getAPTSpsplyReqstStus", key, cond))
            refreshed += 1
            time.sleep(PAUSE)
        else:
            for k in ("cmpet", "score", "special"):
                rec[k] = (prev or {}).get(k, [])
        summarize(rec, today)
        if over and bulk_r is None and (not rec["types"] or (want and not rec["cmpet"])):
            rec["status"] = "todo"          # 아직 받지 못함. 다음 실행에서 이어 받는다
            todo += 1
        apts.append(rec)
        if (i + 1) % 200 == 0 and bulk_r is None:
            log(f"  {i + 1}/{len(recs)} · {int(time.monotonic() - started)}초 · 호출 {calls}회")
    log(f"  경쟁률을 새로 받은 단지 {refreshed}곳" + (f" · 시간이 모자라 다음 실행으로 넘긴 단지 {todo}곳" if todo else ""))

    notices = [tidy_notice(d, "무순위") for d in
               fetch(DETAIL + "getRemndrLttotPblancDetail", key, {"cond[RCRIT_PBLANC_DE::GTE]": since})]
    notices += [tidy_notice(d, "임의공급") for d in
                fetch(DETAIL + "getOPTLttotPblancDetail", key,
                      {"cond[RCRIT_PBLANC_DE::GTE]": since.replace("-", "")})]
    linked = attach_renotices(apts, notices)
    log(f"  무순위·임의공급 공고 {len(notices)}건, 그중 원래 단지와 이어진 것 {linked}건")

    apts.sort(key=lambda a: (a["notice"] or "", a["id"]), reverse=True)
    try:                                              # 분양 주소 → 지도 시군구 코드(지역 화면의 분양 비교에 쓴다)
        from addr_geo import AddrGeo
        ag = AddrGeo()
        for a in apts:
            a["geo"] = ag(a.get("addr"), a.get("sido"))
    except Exception as e:                            # 지도 파일이 없을 때(시험 등)는 건너뛴다
        log("시군구 코드 붙이기 건너뜀: " + type(e).__name__)
    table = builder_table(apts)
    now = dt.datetime.now(KST).isoformat(timespec="seconds")
    head = {
        "since": since, "source": "한국부동산원 청약홈 (공공데이터포털)",
        "note": "접수 건수는 청약홈 최종 수치와 다를 수 있음. status: ok 경쟁률 있음 / pending 접수 전·진행 / "
                "empty 민영인데 경쟁률이 비어 있음 / na 청약홈에서 접수하지 않은 공공분양 / todo 아직 받지 못함.",
        "todo": todo, "top10": TOP10_NAMES, "builders": table,
    }
    drop = ("cmpet", "score", "special", "addr", "zip", "developer", "win", "contract", "pbl", "days")
    keep_pending = ("days", "win")      # 접수 전·진행 단지는 화면에서 일정(1순위일·발표일)을 바로 보여 준다
    light = [{k: v for k, v in a.items() if k not in drop or (a.get("status") == "pending" and k in keep_pending)}
             for a in apts]

    def dump(doc, key_list):
        """단지 하나를 한 줄에 쓴다. 날마다 바뀐 줄만 달라져 저장소가 덜 불어난다."""
        lines = [json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in doc[key_list]]
        rest = {k: v for k, v in doc.items() if k != key_list}
        return (json.dumps(rest, ensure_ascii=False, separators=(",", ":"))[:-1]
                + ',"' + key_list + '":[\n' + ",\n".join(lines) + "\n]}\n")

    # 내용이 그대로면 파일을 다시 쓰지 않는다. 확인한 시각은 meta.json 에 남긴다.
    updated, changed = now, True
    if full_path.exists():
        try:
            before = json.loads(full_path.read_text(encoding="utf-8"))
            same = json.loads(json.dumps({**head, "apt": apts, "renotice": notices}))
            if {k: v for k, v in before.items() if k != "updated"} == same and OUT.exists():
                updated, changed = before.get("updated", now), False
        except ValueError:
            pass
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if changed:
        full = {"updated": now, **head, "renotice": notices, "apt": apts}
        full_path.write_text(dump(full, "apt"), encoding="utf-8")
        OUT.write_text(dump({"updated": now, **head, "apt": light}, "apt"), encoding="utf-8")
    else:                               # 공고 내용은 그대로인데 가벼운 파일에 싣는 항목만 달라진 경우(예: 접수 전 단지의 일정)
        try:
            cur_light = json.loads(OUT.read_text(encoding="utf-8")).get("apt")
        except (OSError, ValueError):
            cur_light = None
        if cur_light != json.loads(json.dumps(light)):
            OUT.write_text(dump({"updated": updated, **head, "apt": light}, "apt"), encoding="utf-8")
    meta_path = OUT.parent / "meta.json"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    meta["cheongyak"] = {"checked": now, "updated": updated, "sites": len(apts), "since": since}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    st = {s: sum(1 for a in apts if a["status"] == s) for s in ("ok", "pending", "empty", "na", "todo")}
    log(f"{'저장' if changed else '바뀐 내용 없음'}: {OUT.relative_to(ROOT)} · 단지 {len(apts)}곳 (경쟁률 있음 {st['ok']}, 접수 전·진행 {st['pending']}, 민영인데 비어 있음 {st['empty']}, 청약홈 접수 아님 {st['na']}, 아직 못 받음 {st['todo']}) · API 호출 {calls}회")
    log("10대 건설사 (민영 · 처음 분양 · 경쟁률이 있는 단지 기준)")
    for r in table:
        log(f"  {r['name']:<14} 단지 {r['sites']:>3} · 일반공급 {r['gen']:>6,} · 1순위 접수 {r['r1']:>8,} · 1순위 경쟁률 {r['r1Rate']} · 미달 단지 {r['short']} · 미달 세대 {r['shortUnits']:,}({r['shortRate']}%) · 컨소 {r['consortium']}")
    if details:
        log("받은 항목 이름(첫 공고): " + ", ".join(sorted(details[0].keys())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
