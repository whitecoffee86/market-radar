#!/usr/bin/env python3
"""재건축·재개발로 이름이 바뀐 단지 잇기 → data/apt_redev.json

국토부 실거래는 재건축 전 단지와 새 단지를 다른 단지로 신고한다. 그래서 지도에 옛 이름(신반포8)과
새 이름(메이플자이)이 같이 서거나, 아직 공사 중이라 옛 이름만 남는다. 거래가 끊긴 옛 단지마다
  1) 같은 동·같은 본번(또는 아주 가까운) 새 단지가 실거래에 있으면 → 그 단지로 잇는다(apt)
  2) 없으면 같은 자리의 청약홈 정비사업 분양(2024년~)을 찾는다 → 새 단지 이름·입주 예정으로 잇는다(cy)
청약 단지 이름이 실거래의 새 단지 이름과 같으면 1)로 본다. 외부 API를 부르지 않는다.

입력: data/apt/<지도 구역>.json, data/apt_geo.json, data/cheongyak_full.json, data/cy_geo.json
출력: {"v":1,"at":..., "cols":[...], "r":{"<지도 구역>":{"<옛 단지>":["apt"|"cy", 새 단지 또는 청약 번호, 새 이름, 준공 연도 또는 입주 예정 연월, 근거]}}}
"""
import datetime as dt
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("REDEV_DATA_DIR") or HERE.parent / "data")
KST = dt.timezone(dt.timedelta(hours=9))
QUIET_DAYS = 365        # 마지막 거래가 이보다 오래되어야 '거래가 끊긴 옛 단지'로 본다
OLD_BUILT = 1998        # 이보다 늦게 지은 단지는 재건축 대상으로 보지 않는다(2000년대 단지는 옆 신축과 헷갈리기 쉽다)
NEW_GAP = 20            # 새 단지는 옛 단지보다 이만큼 이상 늦게 지은 것
NEAR_APT = 130          # 본번이 달라도 이 거리(m) 안이면 같은 자리로 본다
NEAR_CY = 170           # 청약 단지 좌표와의 거리(m)
SAME_LOT_MAX = 300      # 본번이 같아도 이보다 멀면 다른 자리(서초동 1487처럼 부번이 많은 큰 번지)
CY_BACK = 5             # 청약 공고가 옛 단지 마지막 거래보다 이만큼(년) 앞서도 된다(이주·철거 전 거래 끊김)


def log(*a):
    print(*a, flush=True)


def load(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def bon(j):
    m = re.match(r"\s*(?:산\s*)?(\d+)", j or "")
    return m.group(1) if m else ""


def dong(u):
    return (u or "").split(" ")[0]


def meters(p, q):
    if not p or not q:
        return None
    k = math.cos(math.radians((p[1] + q[1]) / 2))
    return math.hypot((p[0] - q[0]) * 111320 * k, (p[1] - q[1]) * 110540)


def norm(n):
    n = re.sub(r"\(.*?\)|\[.*?\]", "", n or "")
    n = re.sub(r"(잔여세대|무순위|임의공급|조합원\s*취소분|공공분양|아파트)", "", n)
    return re.sub(r"[\s·\-_.,]", "", n).lower()


def cy_spots(addr):
    """'서울특별시 서초구 잠원동 59-10번지 외 3필지' → {('잠원동', '59')}"""
    out = set()
    for m in re.finditer(r"([가-힣0-9]+?(?:동|가|리|로))\s*(?:산\s*)?(\d+)(?:-\d+)?\s*(?:번지|일원|일대|외|,|$|\s)", addr or ""):
        out.add((m.group(1), m.group(2)))
    return out


def last_day(a):
    return max((t[2] for t in a.get("t") or []), default=0)


def link_geo(geo, apts, pos, sites, cpos, cut):
    out = {}
    news = [a for a in apts if (a.get("y") or 0) >= 2010]
    by_name = {}
    for a in news:
        by_name.setdefault(norm(a["n"]), a)
    for o in apts:
        y0, ld = o.get("y") or 0, last_day(o)
        if not y0 or y0 > OLD_BUILT or not ld or ld > cut:
            continue
        ly, dn, b0, p0 = ld // 10000, dong(o.get("u")), bon(o.get("j")), pos.get(geo + "|" + o["id"])
        best = None
        for n in news:
            if n["id"] == o["id"] or n["y"] <= ly or n["y"] < y0 + NEW_GAP or dong(n.get("u")) != dn:
                continue                                         # 새 단지는 옛 단지 거래가 끊긴 뒤에 지어졌어야 한다
            d = meters(p0, pos.get(geo + "|" + n["id"]))
            if b0 and bon(n.get("j")) == b0 and (d is None or d <= SAME_LOT_MAX):
                sc = (0, d or 0, "같은 지번")
            elif d is not None and d <= NEAR_APT:
                sc = (1, d, f"{round(d)}m")
            else:
                continue
            if not best or sc[:2] < best[0][:2]:
                best = (sc, n)
        if best:
            n = best[1]
            out[o["id"]] = ["apt", n["id"], n["n"], n["y"], best[0][2]]
            continue
        cb = None
        for s in sites:
            nd = int((s.get("notice") or "0").replace("-", "")[:8] or 0)
            if nd // 10000 < max(ly - CY_BACK, y0 + NEW_GAP) or nd < ld:      # 분양은 옛 단지 거래가 끊긴 뒤
                continue
            d = meters(p0, cpos.get(s["id"]))
            if d is not None and d > SAME_LOT_MAX * 2:
                continue
            spots = cy_spots(s.get("addr"))
            if (dn, b0) in spots and b0:
                sc = (0, d or 0, "청약 주소")
            else:
                if d is None or d > NEAR_CY or (spots and dn not in {x[0] for x in spots}):
                    continue
                sc = (1, d, f"청약 {round(d)}m")
            if not cb or sc[:2] < cb[0][:2] or (sc[:2] == cb[0][:2] and s.get("notice", "") > cb[1].get("notice", "")):
                cb = (sc, s)
        if cb:
            s = cb[1]
            done = by_name.get(norm(s["name"]))
            if done and done["y"] > ly and done["y"] >= y0 + NEW_GAP:
                out[o["id"]] = ["apt", done["id"], done["n"], done["y"], cb[0][2]]
            else:
                nm = re.sub(r"\s*\((?:조합원\s*취소분|잔여세대|무순위)[^)]*\)", "", s["name"]).strip()
                out[o["id"]] = ["cy", s["id"], nm, str(s.get("movein") or ""), cb[0][2]]
    return out


def main():
    today = dt.datetime.now(KST)
    cut = int((today - dt.timedelta(days=QUIET_DAYS)).strftime("%Y%m%d"))
    pos = (load(DATA / "apt_geo.json", {}) or {}).get("pos") or {}
    cyf = load(DATA / "cheongyak_full.json", {}) or {}
    cpos = (load(DATA / "cy_geo.json", {}) or {}).get("pos") or {}
    sites = [s for s in (cyf.get("apt") or []) if s.get("redev") is True or str(s.get("redev")) == "True"]
    by_geo = {}
    for s in sites:
        by_geo.setdefault(s.get("geo") or "", []).append(s)
    res, n_apt, n_cy = {}, 0, 0
    for p in sorted((DATA / "apt").glob("*.json")):
        d = load(p, {}) or {}
        geo = d.get("geo") or p.stem
        r = link_geo(geo, d.get("apts") or [], pos, by_geo.get(geo, []), cpos, cut)
        if r:
            res[geo] = r
            n_apt += sum(1 for v in r.values() if v[0] == "apt")
            n_cy += sum(1 for v in r.values() if v[0] == "cy")
    out = {"v": 1, "at": today.isoformat(timespec="minutes"),
           "cols": ["종류(apt 새 단지 · cy 분양 중)", "새 단지 또는 청약 번호", "새 이름", "준공 연도 또는 입주 예정 연월", "근거"], "r": res}
    (DATA / "apt_redev.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    log(f"재건축·재개발 잇기: 새 단지로 {n_apt}곳 · 분양 중인 새 이름으로 {n_cy}곳 · 지도 구역 {len(res)}곳")
    return 0


if __name__ == "__main__":
    sys.exit(main())
