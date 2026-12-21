#!/usr/bin/env python3
"""국토부 아파트 전월세 실거래가 수집 → data/rent/<지도 구역>.json · data/rent_apt/<지도 구역>.json · data/rent_meta.json

공공데이터포털 "국토교통부_아파트 전월세 실거래가 자료" 활용신청이 되어 있어야 한다(매매와 같은 키).
매매(collect/trades.py)와 같은 방식으로 부르되, 최근 RENT_MONTHS(기본 13)개월만 굴려 가며 들고 있는다.
  - 매번: 최근 3개월을 다시 받는다(확정일자·신고가 늦게 들어온다).
  - 남는 호출로: 아직 안 받은 달을 최근 → 과거 순서로 채운다.
단지는 매매 실거래의 단지 번호(aptSeq)로 맞춘다. 전월세 자료에 번호가 없으면 같은 동·같은 지번의 매매 단지로 잇는다.

출력
  rent/<구역>.json      단지·계약 줄(최근 RENT_MONTHS개월) — 화면의 '최근 전월세' 표
  rent_apt/<구역>.json  단지·면적대마다 최근 6개월 전세 건수·중위 보증금·마지막 전세, 월세 건수 — 화면의 전세가·전세가율
  rent_stats.json       구역마다 달별 전세 건수·전세 3.3㎡당 중위 보증금(전용 기준)
  rent_meta.json        갱신 시각, 받은 달, 건수
키와 키가 들어간 주소는 출력하지 않는다.
"""
import collections
import datetime as dt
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
import trades as T  # noqa: E402  (부르기·다시 부르기·한도 처리는 매매와 같다)

DATA = Path(os.environ.get("RENT_DATA_DIR") or HERE.parent / "data")
T.URL = os.environ.get("RENT_API_URL") or "https://apis.data.go.kr/1613000/RTMSDataSvcAptRent/getRTMSDataSvcAptRent"
T.CALLS_MAX = int(os.environ.get("RENT_CALLS") or 2500)
T.MODE = os.environ.get("RENT_MODE") or os.environ.get("TR_MODE") or "full"
T.API_NAME = "아파트 전월세 실거래가 자료"
MONTHS = int(os.environ.get("RENT_MONTHS") or 13)
BUDGET_MIN = float(os.environ.get("RENT_BUDGET_MIN") or 25)
RECENT = 3
WIN6 = 183                       # 단지 요약에 쓰는 '최근 6개월'(일)
FLAG_RENEW, FLAG_RR = 1, 2       # 갱신 계약, 계약갱신요구권 사용
PY = 3.3058
log = T.log


def parse(it, ym):
    """API 한 건 → (단지 열쇠, 단지 정보, 계약 줄). 쓸 수 없는 건은 None."""
    dep, mon = T.to_int(it.get("deposit"), -1), T.to_int(it.get("monthlyRent"), 0)
    try:
        area = round(float(it.get("excluUseAr") or 0), 2)
    except ValueError:
        area = 0.0
    if dep < 0 or area <= 0:
        return None
    mo, day = T.to_int(it.get("dealMonth"), int(ym[4:])), T.to_int(it.get("dealDay"), 1)
    name, umd, jibun = it.get("aptNm") or "", (it.get("umdNm") or "").strip(), (it.get("jibun") or "").strip()
    key = it.get("aptSeq") or f"{it.get('sggCd') or ''}-{umd}-{jibun}-{name}"
    flag = (FLAG_RENEW if "갱신" in (it.get("contractType") or "") else 0) | (FLAG_RR if (it.get("useRRRight") or "").strip() in ("사용", "Y") else 0)
    ymd = T.to_int(it.get("dealYear"), int(ym[:4])) * 10000 + mo * 100 + day
    return key, [name, umd, jibun, T.to_int(it.get("buildYear"))], [ymd, area, T.to_int(it.get("floor")), dep, mon, flag]


def load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def month_list(today):
    out, y, m = [], today.year, today.month
    for _ in range(MONTHS):
        out.append(f"{y}{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


def trade_index(geo):
    """매매 단지: 번호 → 이름, (동, 지번) → 번호"""
    a = load(DATA / "apt" / f"{geo}.json", {}) or {}
    ids, by_lot = set(), {}
    for x in a.get("apts") or []:
        ids.add(x["id"])
        by_lot.setdefault((x.get("u", "").split(" ")[0], x.get("j", "")), []).append(x)
    return ids, by_lot


def match(key, meta, ids, by_lot):
    if key in ids:
        return key
    c = by_lot.get((meta[1].split(" ")[0], meta[2])) or []
    if len(c) == 1:
        return c[0]["id"]
    if c:                                              # 같은 지번에 여러 단지면 이름이 겹치는 쪽
        nm = meta[0].replace(" ", "")
        best = max(c, key=lambda x: (len(set(nm) & set(x["n"].replace(" ", ""))), x.get("c", 0)))
        return best["id"]
    return None


def summarize(geos, months, today):
    cut6 = int((today - dt.timedelta(days=WIN6)).strftime("%Y%m%d"))
    stats, n_rows, n_apts = {}, 0, 0
    (DATA / "rent_apt").mkdir(parents=True, exist_ok=True)
    for geo in geos:
        f = load(DATA / "rent" / f"{geo}.json", None)
        if not f or not f.get("rows"):
            (DATA / "rent_apt" / f"{geo}.json").write_text('{"v":1,"geo":"%s","apts":{}}\n' % geo, encoding="utf-8")
            continue
        ids = [a[0] for a in f["apts"]]
        per = collections.defaultdict(list)
        cnt = {m: [0, []] for m in months}
        for ai, ymd, area, fl, dep, mon, flag in f["rows"]:
            n_rows += 1
            per[(ids[ai], int(area))].append((ymd, dep, mon, fl, flag, area))
            m = str(ymd // 100)
            if m in cnt and mon == 0:
                cnt[m][0] += 1
                cnt[m][1].append(dep / area * PY)
        out = collections.defaultdict(list)
        for (aid, typ), L in per.items():
            je = sorted(x for x in L if x[2] == 0)
            je6 = [x for x in je if x[0] >= cut6]
            wo6 = [x for x in L if x[2] > 0 and x[0] >= cut6]
            last = je[-1] if je else None
            out[aid].append([typ, len(je6), round(statistics.median(x[1] for x in je6)) if je6 else 0,
                             last[0] if last else 0, last[1] if last else 0, len(wo6),
                             round(statistics.median(x[1] for x in wo6)) if wo6 else 0, round(statistics.median(x[2] for x in wo6)) if wo6 else 0])
        for v in out.values():
            v.sort(key=lambda t: -t[1])
        n_apts += len(out)
        stats[geo] = [[cnt[m][0], round(statistics.median(cnt[m][1])) if cnt[m][1] else 0] for m in months]
        T.write_json(DATA / "rent_apt" / f"{geo}.json", {"v": 1, "geo": geo, "cols": ["면적대", "최근 6개월 전세 건수", "전세 중위 만원", "마지막 전세 계약일", "마지막 전세 만원",
                                                                                     "최근 6개월 월세 건수", "월세 보증금 중위 만원", "월세 중위 만원"], "apts": out})
    return stats, n_rows, n_apts


def main():
    key = T.get_key()
    if not key:
        log("::warning::DATA_GO_KR_KEY 가 없어 전월세 수집을 건너뜁니다.")
        return 0
    socket.setdefaulttimeout(45)
    today = T.now()
    regions = json.loads((HERE / "regions.json").read_text(encoding="utf-8"))
    targets = {r["lawd"]: {r["geo"]} | set((r.get("umd") or {}).values()) for r in regions}
    geos = sorted(set().union(*targets.values()))
    months = month_list(today)
    sp = DATA / "rent_state.json"
    state = load(sp, {"v": 1, "months": {}})
    state["months"] = {m: v for m, v in state["months"].items() if m in months}       # 창 밖으로 나간 달은 잊는다
    recent = months[-RECENT:][::-1] if T.MODE == "full" else []
    broken = [m for m in reversed(months) if m in state["months"] and state["months"][m].get("miss")]
    never = [m for m in reversed(months) if m not in state["months"]]
    todo = []
    for m in recent + broken + never:
        if m not in todo:
            todo.append(m)
    if not todo:
        log("전월세: 채울 달이 없습니다.")
    files = {g: load(DATA / "rent" / f"{g}.json", None) or {"apts": [], "rows": []} for g in geos}
    book = {}                                                   # 구역 → {단지 열쇠: [정보]}, 줄은 (열쇠, ...)
    for g, f in files.items():
        ids = [a[0] for a in f["apts"]]
        book[g] = {"meta": {a[0]: a[1:] for a in f["apts"]}, "rows": [(ids[r[0]],) + tuple(r[1:]) for r in f["rows"]]}
    lots = {g: trade_index(g) for g in geos}
    t0, did, first = time.monotonic(), [], True
    for ym in todo:
        had = state["months"].get(ym)
        miss0 = set((had or {}).get("miss") or [])
        part = bool(had and miss0 and ym not in recent)
        regs = [r for r in regions if not part or r["lawd"] in miss0]
        if T.calls + int(len(regs) * 1.3) > T.CALLS_MAX:
            log(f"전월세: 호출 한도({T.CALLS_MAX})에 가까워 멈춥니다.")
            break
        if (time.monotonic() - t0) / 60 > BUDGET_MIN:
            log(f"전월세: 시간 한도({BUDGET_MIN:.0f}분)에 닿아 멈춥니다.")
            break
        got, miss = {}, []
        with ThreadPoolExecutor(T.WORKERS) as ex:
            futs = [(r["lawd"], ex.submit(T.fetch_lawd, key, r["lawd"], ym)) for r in regs]
            for lawd, fu in futs:
                try:
                    items = fu.result()
                except T.Stop:
                    continue
                if items is None:
                    miss.append(lawd)
                else:
                    got[lawd] = items
        if T.stop:
            log("::warning::전월세: " + ("하루 호출 한도에 닿았습니다." if T.stop == "limit" else "서버가 계속 응답하지 않습니다.") + " 받은 데까지 저장합니다.")
            break
        if first and got:
            sample = next((v[0] for v in got.values() if v), None)
            if sample:
                log("전월세 응답 열: " + ", ".join(sample.keys()))
            first = False
        fresh_geo = collections.defaultdict(list)
        bad = set().union(set(), *(targets[c] for c in miss))
        for r in regs:
            if r["lawd"] not in got:
                continue
            for it in got[r["lawd"]]:
                p = parse(it, ym)
                if not p:
                    continue
                k, meta, row = p
                g = (r.get("umd") or {}).get(meta[1].split()[0] if meta[1] else "", r["geo"])
                ids, by_lot = lots[g]
                k = match(k, meta, ids, by_lot) or k
                book[g]["meta"][k] = meta
                fresh_geo[g].append((k,) + tuple(row))
        n = 0
        mo = int(ym)
        touched = set().union(*(targets[r["lawd"]] for r in regs)) - bad
        for g in touched:
            keep = [x for x in book[g]["rows"] if x[1] // 100 != mo]
            book[g]["rows"] = keep + fresh_geo.get(g, [])
            n += len(fresh_geo.get(g, []))
        state["months"][ym] = {"at": today.isoformat(timespec="minutes"), "rows": n + ((had or {}).get("rows", 0) if part else 0)}
        if miss:
            state["months"][ym]["miss"] = sorted(miss)
        did.append(ym)
        log(f"  전월세 {ym[:4]}-{ym[4:]}: {n:,}건" + (f" · 못 받은 코드 {len(miss)}개" if miss else "") + f" · 누적 호출 {T.calls}")
    # 쓰기: 창 안의 달만, 쓰이는 단지만
    lo = int(months[0]) * 100
    (DATA / "rent").mkdir(parents=True, exist_ok=True)
    for g in geos:
        rows = sorted((x for x in book[g]["rows"] if x[1] >= lo), key=lambda x: (x[1], x[0]))
        keys = sorted({x[0] for x in rows})
        idx = {k: i for i, k in enumerate(keys)}
        with (DATA / "rent" / f"{g}.json").open("w", encoding="utf-8") as fh:
            fh.write('{"v":1,"geo":"%s","cols":["단지","계약일","전용㎡","층","보증금 만원","월세 만원","표시(1 갱신·2 갱신요구권)"],\n"apts":[\n' % g)
            fh.write(",\n".join(json.dumps([k] + list(book[g]["meta"].get(k, ["", "", "", 0])), ensure_ascii=False, separators=(",", ":")) for k in keys))
            fh.write('\n],\n"rows":[\n')
            fh.write(",\n".join("[%d,%d,%s,%d,%d,%d,%d]" % (idx[x[0]], x[1], ("%.2f" % x[2]).rstrip("0").rstrip("."), x[3], x[4], x[5], x[6]) for x in rows))
            fh.write("\n]}\n")
    stats, n_rows, n_apts = summarize(geos, months, today)
    T.write_json(DATA / "rent_stats.json", {"v": 1, "months": months, "cols": ["전세 건수", "전세 3.3㎡당 중위 만원(전용 기준)"], "geo": stats})
    T.write_json(sp, state)
    have = [m for m in months if m in state["months"] and not state["months"][m].get("miss")]
    T.write_json(DATA / "rent_meta.json", {"asof": today.isoformat(timespec="minutes"), "months": months, "monthsDone": len(have), "rows": n_rows, "apts": n_apts, "stop": T.stop})
    log(f"전월세 수집 끝 · 이번에 {len(did)}개월 · 호출 {T.calls}회 · 보유 {len(have)}/{len(months)}개월 · 계약 {n_rows:,}건 · 단지 {n_apts:,}곳")
    return 0


if __name__ == "__main__":
    sys.exit(main())
