#!/usr/bin/env python3
"""국토부 오피스텔 매매 실거래 수집 → data/offi/<지도 구역>.json · data/offi_rows.json · data/offi_geo.json · data/offi_meta.json

공공데이터포털 "국토교통부_오피스텔 매매 실거래가 자료" 활용신청이 되어 있어야 한다(매매와 같은 키).
최근 OFFI_MONTHS(기본 13)개월을 굴려 가며 들고 있는다(매번 최근 3개월을 다시 받는다).
같은 지도 구역·법정동·지번·이름이면 같은 건물로 묶고, 카카오 주소 검색으로 건물 좌표를 한 번씩 찾아 둔다(KAKAO_REST_KEY).

출력
  offi_rows.json      거래 줄 [지도 구역, 건물명, 동, 지번, 계약일, 전용㎡, 층, 만원, 준공연도, 표시(1 해제)] — 다음 실행이 이어 받는 원본
  offi/<구역>.json    apts: [id, 이름, 동, 지번, 준공연도, 경도, 위도, 1년 거래, 마지막 계약일, 마지막 만원, 마지막 전용㎡, 1년 3.3㎡당 중위 만원]
                      rows: [건물 순번, 계약일, 전용㎡, 층, 만원, 표시]
  offi_geo.json       "구역|id" → [경도, 위도], 못 찾은 횟수
키와 키가 들어간 주소는 출력하지 않는다.
"""
import collections
import datetime as dt
import hashlib
import json
import os
import socket
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import trades as T  # noqa: E402

DATA = Path(os.environ.get("OFFI_DATA_DIR") or HERE.parent / "data")
T.URL = os.environ.get("OFFI_API_URL") or "https://apis.data.go.kr/1613000/RTMSDataSvcOffiTrade/getRTMSDataSvcOffiTrade"
T.API_NAME = "오피스텔 매매 실거래가 자료"
T.CALLS_MAX = int(os.environ.get("OFFI_CALLS") or 2500)
T.MODE = os.environ.get("OFFI_MODE") or os.environ.get("TR_MODE") or "full"
MONTHS = int(os.environ.get("OFFI_MONTHS") or 13)
BUDGET_MIN = float(os.environ.get("OFFI_BUDGET_MIN") or 20)
GEO_CALLS = int(os.environ.get("OFFI_GEO_CALLS") or 6000)
RECENT = 3
PY = 3.3058
log = T.log


def load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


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
    flag = 1 if (it.get("cdealType") or "").strip() else 0
    return [(it.get("offiNm") or "").strip(), (it.get("umdNm") or "").strip(), (it.get("jibun") or "").strip(), ymd, area,
            T.to_int(it.get("floor")), amt, T.to_int(it.get("buildYear")), flag]


def month_list(today):
    out, y, m = [], today.year, today.month
    for _ in range(MONTHS):
        out.append(f"{y}{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


def bid(name, umd, jibun):
    return hashlib.md5(f"{umd}|{jibun}|{name}".encode("utf-8")).hexdigest()[:8]


def build(rows, today, pos):
    """거래 줄 → 구역별 건물 목록·거래"""
    cut12 = int((today - dt.timedelta(days=365)).strftime("%Y%m%d"))
    by_geo = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        by_geo[r[0]][(r[1], r[2], r[3])].append(r)
    out = {}
    for g, groups in by_geo.items():
        apts, lines = [], []
        for (name, umd, jibun), L in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            i = bid(name, umd, jibun)
            live = sorted((r for r in L if not r[9]), key=lambda r: r[4])
            last = live[-1] if live else sorted(L, key=lambda r: r[4])[-1]
            y12 = [r for r in live if r[4] >= cut12]
            ppy = round(statistics.median(r[7] / (r[5] / PY) for r in y12)) if y12 else 0
            p = pos.get(g + "|" + i) or [0, 0]
            ai = len(apts)
            apts.append([i, name, umd, jibun, max(r[8] for r in L), p[0], p[1], len(y12), last[4], last[7], last[5], ppy])
            for r in sorted(L, key=lambda r: -r[4]):
                lines.append([ai, r[4], r[5], r[6], r[7], r[9]])
        out[g] = {"apts": apts, "rows": lines}
    return out


def geocode(rows, regions):
    """새 건물마다 카카오 주소 검색으로 좌표를 한 번씩 찾는다."""
    gp = DATA / "offi_geo.json"
    G = load(gp, {"v": 1, "pos": {}, "miss": {}})
    pos, miss = G["pos"], G["miss"]
    key = (os.environ.get("KAKAO_REST_KEY") or "").strip()
    if not key:
        log("::warning::KAKAO_REST_KEY 가 없어 오피스텔 좌표 찾기를 건너뜁니다.")
        return pos
    import geocode as GC
    GC.CALLS_MAX = GEO_CALLS
    names = collections.defaultdict(list)
    for r in regions:
        sgg = "" if r["lawd"] == "36110" else r["name"]
        for g in [r["geo"]] + list((r.get("umd") or {}).values()):
            names[g].append((GC.SIDO[r["lawd"][:2]], sgg))
            if r["sido"] in GC.OLD_SIDO:
                names[g].append((GC.OLD_SIDO[r["sido"]], sgg))
    cnt = collections.Counter()
    for r in rows:
        cnt[(r[0], r[1], r[2], r[3])] += 1
    todo = []
    for (g, name, umd, jibun), n in cnt.items():
        k = g + "|" + bid(name, umd, jibun)
        if k not in pos and miss.get(k, 0) < 2 and umd and jibun:
            todo.append((-n, k, g, {"n": name, "u": umd, "j": jibun}))
    todo.sort(key=lambda t: (miss.get(t[1], 0), t[0]))
    batch = todo[:max(0, GEO_CALLS // 2)]
    found = fail = errs = 0

    def one(t):
        _, k, g, a = t
        try:
            return k, GC.find(key, names.get(g) or [("", "")], a), None
        except Exception as e:  # noqa: BLE001
            return k, None, str(e)[:80]

    with ThreadPoolExecutor(4) as ex:
        for k, p, err in ex.map(one, batch):
            if err is not None:
                errs += 1
                continue
            if p:
                pos[k] = list(p)
                miss.pop(k, None)
                found += 1
            else:
                miss[k] = miss.get(k, 0) + 1
                fail += 1
    T.write_json(gp, {"v": 1, "note": "지도 구역|건물 id → [경도, 위도] (카카오 주소 검색)", "pos": pos, "miss": miss})
    log(f"오피스텔 좌표 · 이번에 찾음 {found:,} · 못 찾음 {fail:,} · 오류 {errs:,} · 좌표 있는 건물 {len(pos):,}/{len(cnt):,}" + (f" · 멈춤: {GC.stop}" if GC.stop else ""))
    return pos


def main():
    key = T.get_key()
    if not key:
        log("::warning::DATA_GO_KR_KEY 가 없어 오피스텔 수집을 건너뜁니다.")
        return 0
    socket.setdefaulttimeout(45)
    today = T.now()
    regions = json.loads((HERE / "regions.json").read_text(encoding="utf-8"))
    months = month_list(today)
    sp = DATA / "offi_state.json"
    state = load(sp, {"v": 1, "months": {}})
    state["months"] = {m: v for m, v in state["months"].items() if m in months}
    recent = months[-RECENT:][::-1] if T.MODE == "full" else []
    broken = [m for m in reversed(months) if m in state["months"] and state["months"][m].get("miss")]
    never = [m for m in reversed(months) if m not in state["months"]]
    todo = []
    for m in recent + broken + never:
        if m not in todo:
            todo.append(m)
    old = load(DATA / "offi_rows.json", {}) or {}
    rows = [tuple(r) for r in old.get("rows") or []]
    t0, did = time.monotonic(), []
    for ym in todo:
        had = state["months"].get(ym)
        miss0 = set((had or {}).get("miss") or [])
        part = bool(had and miss0 and ym not in recent)
        regs = [r for r in regions if not part or r["lawd"] in miss0]
        if T.calls + int(len(regs) * 1.2) > T.CALLS_MAX or (time.monotonic() - t0) / 60 > BUDGET_MIN:
            log("오피스텔: 호출·시간 한도에 가까워 멈춥니다.")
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
            log("::warning::오피스텔: " + ("하루 호출 한도에 닿았습니다." if T.stop == "limit" else "서버가 계속 응답하지 않습니다.") + " 받은 데까지 저장합니다.")
            break
        mo = int(ym)
        done_geos, fresh = set(), []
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
        log(f"  오피스텔 {ym[:4]}-{ym[4:]}: {len(fresh):,}건" + (f" · 못 받은 코드 {len(miss)}개" if miss else "") + f" · 누적 호출 {T.calls}")
    lo = int(months[0]) * 100
    rows = sorted((x for x in rows if x[4] >= lo), key=lambda x: (x[0], x[1], x[4]))
    T.write_json(DATA / "offi_rows.json", {"v": 1, "cols": ["지도 구역", "건물명", "동", "지번", "계약일", "전용㎡", "층", "만원", "준공연도", "표시(1 해제)"], "rows": [list(x) for x in rows]})
    T.write_json(sp, state)
    pos = geocode(rows, regions)
    per = build(rows, today, pos)
    od = DATA / "offi"
    od.mkdir(parents=True, exist_ok=True)
    for f in od.glob("*.json"):
        if f.stem not in per:
            f.unlink()
    cols = ["id", "건물명", "동", "지번", "준공연도", "경도", "위도", "1년 거래", "마지막 계약일", "마지막 만원", "마지막 전용㎡", "1년 3.3㎡당 중위 만원"]
    for g, d in per.items():
        T.write_json(od / f"{g}.json", {"v": 1, "geo": g, "asof": today.isoformat(timespec="minutes"), "cols": cols, "rowCols": ["건물 순번", "계약일", "전용㎡", "층", "만원", "표시(1 해제)"], **d})
    have = [m for m in months if m in state["months"] and not state["months"][m].get("miss")]
    nb = sum(len(d["apts"]) for d in per.values())
    T.write_json(DATA / "offi_meta.json", {"asof": today.isoformat(timespec="minutes"), "months": months, "monthsDone": len(have), "rows": len(rows), "bldgs": nb, "stop": T.stop})
    log(f"오피스텔 수집 끝 · 이번에 {len(did)}개월 · 호출 {T.calls}회 · 보유 {len(have)}/{len(months)}개월 · 거래 {len(rows):,}건 · 건물 {nb:,}곳")
    return 0


if __name__ == "__main__":
    sys.exit(main())
