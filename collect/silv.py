#!/usr/bin/env python3
"""국토부 아파트 분양권·입주권 전매 실거래 수집 → data/silv.json · data/silv_sum.json · data/silv_meta.json

공공데이터포털 "국토교통부_아파트 분양권전매 실거래가 자료" 활용신청이 되어 있어야 한다(매매와 같은 키).
최근 SILV_MONTHS(기본 13)개월을 굴려 가며 들고 있는다(매번 최근 3개월을 다시 받는다).
거래는 청약홈 분양 단지(data/cheongyak_full.json)와 같은 시군구·비슷한 이름으로 잇고, 같은 주택형의 분양가와 견줘
웃돈(거래금액 − 분양가)을 셈한다. 입주권(조합원 몫)은 분양가가 없어 웃돈을 세지 않는다.

출력
  silv.json      거래 줄 [지도 구역, 단지명, 동, 지번, 계약일, 전용㎡, 층, 만원, 분/입, 표시(1 해제)]
  silv_sum.json  청약 단지마다 주택형별 분양가·최근 거래·웃돈, 구역마다 거래가 많은 단지
키와 키가 들어간 주소는 출력하지 않는다.
"""
import collections
import datetime as dt
import json
import os
import re
import socket
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import trades as T  # noqa: E402

DATA = Path(os.environ.get("SILV_DATA_DIR") or HERE.parent / "data")
T.URL = os.environ.get("SILV_API_URL") or "https://apis.data.go.kr/1613000/RTMSDataSvcSilvTrade/getRTMSDataSvcSilvTrade"
T.API_NAME = "아파트 분양권전매 실거래가 자료"
T.CALLS_MAX = int(os.environ.get("SILV_CALLS") or 2500)
T.MODE = os.environ.get("SILV_MODE") or os.environ.get("TR_MODE") or "full"
MONTHS = int(os.environ.get("SILV_MONTHS") or 13)
BUDGET_MIN = float(os.environ.get("SILV_BUDGET_MIN") or 20)
RECENT = 3
WIN6 = 183
log = T.log


def load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def norm(n):
    n = re.sub(r"\(.*?\)|\[.*?\]", "", n or "")
    n = re.sub(r"(아파트|잔여세대|무순위|임의공급|조합원\s*취소분|\d+단지$|\d+블록|[A-Z]\d*블록)", "", n)
    return re.sub(r"[\s·\-_.,]", "", n).lower()


def parse(it, ym):
    amt = T.to_int(it.get("dealAmount"), -1)
    try:
        area = round(float(it.get("excluUseAr") or 0), 2)
    except ValueError:
        area = 0.0
    if amt <= 0 or area <= 0:
        return None
    mo, day = T.to_int(it.get("dealMonth"), int(ym[4:])), T.to_int(it.get("dealDay"), 1)
    ymd = T.to_int(it.get("dealYear"), int(ym[:4])) * 10000 + mo * 100 + day
    kind = "입" if "입" in (it.get("ownershipGbn") or "") else "분"
    flag = 1 if (it.get("cdealType") or "").strip() else 0
    return [(it.get("aptNm") or "").strip(), (it.get("umdNm") or "").strip(), (it.get("jibun") or "").strip(), ymd, area, T.to_int(it.get("floor")), amt, kind, flag]


def month_list(today):
    out, y, m = [], today.year, today.month
    for _ in range(MONTHS):
        out.append(f"{y}{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


def link_sites(rows, today):
    """거래(구역·단지명)를 청약 단지에 잇고, 주택형별 분양가·최근 거래·웃돈을 셈한다."""
    cyf = load(DATA / "cheongyak_full.json", {}) or {}
    sites = [a for a in cyf.get("apt") or [] if a.get("geo") and a.get("types")]
    by_geo = collections.defaultdict(list)
    for a in sites:
        by_geo[a["geo"]].append((norm(a["name"]), a))
    cut6 = int((today - dt.timedelta(days=WIN6)).strftime("%Y%m%d"))
    groups = collections.defaultdict(list)
    for r in rows:
        groups[(r[0], r[1])].append(r)
    out, top = {}, collections.defaultdict(list)
    for (geo, name), L in groups.items():
        live = [r for r in L if not r[9]]
        top[geo].append([name, L[0][2], len(live), max((r[4] for r in live), default=0)])
        nn = norm(name)
        best = None
        for sn, a in by_geo.get(geo, []):
            if not nn or not sn:
                continue
            if nn == sn or (len(nn) >= 3 and nn in sn) or (len(sn) >= 3 and sn in nn):
                sc = (nn == sn, -abs(len(nn) - len(sn)), a.get("notice") or "")
                if not best or sc > best[0]:
                    best = (sc, a)
        if not best:
            continue
        a = best[1]
        types = sorted(a["types"], key=lambda t: t.get("ar") or 0)
        rec = out.setdefault(a["id"], {"n": a["name"], "names": [], "t": {}})
        if name not in rec["names"]:
            rec["names"].append(name)
        for r in live:
            t = min(types, key=lambda t: abs((t.get("ar") or 0) - r[5]))
            if abs((t.get("ar") or 0) - r[5]) > 1.5:
                continue
            k = int(t["ar"])
            x = rec["t"].setdefault(k, {"ar": k, "price": [], "rows": []})
            if t.get("price"):
                x["price"].append(t["price"])
            x["rows"].append((r[4], r[7], r[6], r[8], t.get("price") or 0))
    res = {}
    for cid, rec in out.items():
        tl = []
        for k, x in sorted(rec["t"].items()):
            rows_k = sorted(x["rows"])
            b6 = [r for r in rows_k if r[0] >= cut6 and r[3] == "분" and r[4]]
            prem = [r[1] - r[4] for r in b6]
            last = rows_k[-1]
            tl.append([k, max(x["price"]) if x["price"] else 0, len([r for r in rows_k if r[0] >= cut6]), round(statistics.median(r[1] for r in b6)) if b6 else 0,
                       round(statistics.median(prem)) if prem else 0, last[0], last[1], last[2], last[3], len(rows_k)])
        res[cid] = {"n": rec["n"], "names": rec["names"], "t": tl}
    tops = {g: sorted(v, key=lambda x: -x[2])[:15] for g, v in top.items()}
    return res, tops


def main():
    key = T.get_key()
    if not key:
        log("::warning::DATA_GO_KR_KEY 가 없어 분양권 수집을 건너뜁니다.")
        return 0
    socket.setdefaulttimeout(45)
    today = T.now()
    regions = json.loads((HERE / "regions.json").read_text(encoding="utf-8"))
    months = month_list(today)
    sp = DATA / "silv_state.json"
    state = load(sp, {"v": 1, "months": {}})
    state["months"] = {m: v for m, v in state["months"].items() if m in months}
    recent = months[-RECENT:][::-1] if T.MODE == "full" else []
    broken = [m for m in reversed(months) if m in state["months"] and state["months"][m].get("miss")]
    never = [m for m in reversed(months) if m not in state["months"]]
    todo = []
    for m in recent + broken + never:
        if m not in todo:
            todo.append(m)
    old = load(DATA / "silv.json", {}) or {}
    rows = [tuple(r) for r in old.get("rows") or []]
    t0, did, first = time.monotonic(), [], True
    for ym in todo:
        had = state["months"].get(ym)
        miss0 = set((had or {}).get("miss") or [])
        part = bool(had and miss0 and ym not in recent)
        regs = [r for r in regions if not part or r["lawd"] in miss0]
        if T.calls + int(len(regs) * 1.2) > T.CALLS_MAX or (time.monotonic() - t0) / 60 > BUDGET_MIN:
            log("분양권: 호출·시간 한도에 가까워 멈춥니다.")
            break
        got, miss = {}, []
        with ThreadPoolExecutor(T.WORKERS) as ex:
            futs = [(r, ex.submit(T.fetch_lawd, key, r["lawd"], ym)) for r in regs]
            for r, fu in futs:
                try:
                    items = fu.result()
                except T.Stop:
                    continue
                if items is None:
                    miss.append(r["lawd"])
                else:
                    got[r["lawd"]] = (r, items)
        if T.stop:
            log("::warning::분양권: " + ("하루 호출 한도에 닿았습니다." if T.stop == "limit" else "서버가 계속 응답하지 않습니다.") + " 받은 데까지 저장합니다.")
            break
        if first:
            sample = next((v[1][0] for v in got.values() if v[1]), None)
            if sample:
                log("분양권 응답 열: " + ", ".join(sample.keys()) + " · 예 ownershipGbn=" + str(sample.get("ownershipGbn")))
                first = False
        mo = int(ym)
        done_geos = set()
        fresh = []
        for lawd, (r, items) in got.items():
            for it in items:
                p = parse(it, ym)
                if not p:
                    continue
                g = (r.get("umd") or {}).get(p[1].split()[0] if p[1] else "", r["geo"])
                fresh.append((g,) + tuple(p))
            done_geos |= {r["geo"]} | set((r.get("umd") or {}).values())
        rows = [x for x in rows if not (x[4] // 100 == mo and x[0] in done_geos)] + fresh
        state["months"][ym] = {"at": today.isoformat(timespec="minutes"), "rows": len(fresh)}
        if miss:
            state["months"][ym]["miss"] = sorted(miss)
        did.append(ym)
        log(f"  분양권 {ym[:4]}-{ym[4:]}: {len(fresh):,}건" + (f" · 못 받은 코드 {len(miss)}개" if miss else "") + f" · 누적 호출 {T.calls}")
    lo = int(months[0]) * 100
    rows = sorted((x for x in rows if x[4] >= lo), key=lambda x: (x[0], x[1], x[4]))
    T.write_json(DATA / "silv.json", {"v": 1, "cols": ["지도 구역", "단지명", "동", "지번", "계약일", "전용㎡", "층", "만원", "분/입", "표시(1 해제)"], "rows": [list(x) for x in rows]})
    res, tops = link_sites(rows, today)
    T.write_json(DATA / "silv_sum.json", {"v": 1, "asof": today.isoformat(timespec="minutes"),
                                         "cols": ["전용 면적대", "분양가 만원(최고)", "최근 6개월 거래", "최근 6개월 분양권 중위 만원", "웃돈 중위 만원", "마지막 계약일", "마지막 만원", "마지막 층", "마지막 분/입", "1년 거래"],
                                         "cy": res, "topCols": ["단지명", "동", "1년 거래", "마지막 계약일"], "top": tops})
    T.write_json(sp, state)
    have = [m for m in months if m in state["months"] and not state["months"][m].get("miss")]
    T.write_json(DATA / "silv_meta.json", {"asof": today.isoformat(timespec="minutes"), "months": months, "monthsDone": len(have), "rows": len(rows), "sites": len(res), "stop": T.stop})
    log(f"분양권 수집 끝 · 이번에 {len(did)}개월 · 호출 {T.calls}회 · 보유 {len(have)}/{len(months)}개월 · 거래 {len(rows):,}건 · 청약 단지와 이음 {len(res)}곳")
    return 0


if __name__ == "__main__":
    sys.exit(main())
