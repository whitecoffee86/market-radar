"""한국부동산원 R-ONE 월별 아파트 매매 매입자 연령대·거주지 → data/buyers.json  (수요자 보기)

환경변수
  RONE_API_KEY   R-ONE Open API 인증키 (필수, rone.py 와 같은 키)
  BUY_SINCE      처음 받을 달(YYYYMM, 기본: 지금부터 36개월 전)
  BUY_FULL       1 이면 처음부터 다시 받는다
  BUY_BUDGET     이번 실행에서 쓸 시간(초, 기본 420). 부동산원이 느려 달마다 받고, 시간이 다 되면 받은 데까지 저장하고
                 나머지는 다음 실행이 잇는다(최신 달부터 거꾸로).
  RONE_API_URL, RONE_DATA_DIR, GEO_JSON, BUY_NOW  시험용

통계표
  A_2024_00610  (월) 매입자연령대별 아파트매매거래현황 — 20대이하·30대·40대·50대·60대·70대이상·기타(법인 등)
  A_2024_00609  (월) 매입자거주지별 아파트매매거래현황 — 관할시군구내·관할시도내·관할시도외_서울·관할시도외_기타
  단위는 동(호)수(건수). 부동산원 지역 이름을 2018 지도 코드로 맞춘다(rone.py 와 같은 방식).
  '(구)'가 붙은 옛 지역과 개편 뒤 새 지역이 같은 코드로 모이면, 그 달에 새 지역 값이 있으면 새 것을, 없으면 옛 것을 쓴다.

data/buyers.json
  asof, months ["2024-01", ...]
  age_cls ["20대이하","30대","40대","50대","60대","70대이상","기타"]
  res_cls ["관할시군구내","관할시도내","관할시도외_서울","관할시도외_기타"]
  age / res : {코드: [첫 달 번호, [달별 건수…] 또는 null, ...]}
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rone  # noqa: E402  (fetch, SIDO, MANUAL 을 같이 쓴다)

DATA = os.environ.get("RONE_DATA_DIR", "data")
GEO = os.environ.get("GEO_JSON", "geo.json")
FULL = os.environ.get("BUY_FULL", "") == "1"
BUDGET = float(os.environ.get("BUY_BUDGET", "") or 420)
KST = timezone(timedelta(hours=9))
TABLES = {"age": ("A_2024_00610", ["20대이하", "30대", "40대", "50대", "60대", "70대이상", "기타"]),
          "res": ("A_2024_00609", ["관할시군구내", "관할시도내", "관할시도외_서울", "관할시도외_기타"])}
GJ = {"동구", "서구", "남구", "북구", "광산구"}          # 광주 자치구 이름(전남광주 아래에서 광주로 본다)
MANUAL = dict(rone.MANUAL, **{"인천>검단구": ["23080"], "대구>군위군": ["37310"]})
log = rone.log


def build_map():
    recs = json.load(open(GEO, encoding="utf-8"))
    by = {(r["c"][:2], r["n"]): r["c"] for r in recs if r["t"] == "sgg"}

    def code_of(full):
        parts = [p.replace("(구)", "") for p in full.split(">")]
        key = ">".join(parts)
        if key in MANUAL:
            return MANUAL[key]
        if parts[0] == "전남광주":
            parts = parts[1:]
            if not parts:
                return []
            if parts[0] not in ("광주", "전남"):          # 전남광주>동구 처럼 시도 없이 바로 구·군
                parts = (["광주"] if parts[0] in GJ and len(parts) == 1 and (("24", parts[0]) in by) else ["전남"]) + parts
        if len(parts) == 1:
            c = "00" if parts[0] == "전국" else rone.SIDO.get(parts[0])
            return [c] if c else []
        s = rone.SIDO.get(parts[0])
        if not s:
            return []
        c = by.get((s, " ".join(parts[1:])))
        return [c] if c else []
    return code_of


def month_add(ym, k):
    y, m = int(ym[:4]), int(ym[4:])
    m += k
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    return "%04d%02d" % (y, m)


def unpack(f):
    out, i = {}, f[0]
    for v in f[1:]:
        if v is not None:
            out[i] = v
        i += 1
    return out


def main():
    if not rone.KEY:
        sys.exit("::error::RONE_API_KEY 가 없습니다. GitHub Secrets 에 등록해 주세요.")
    t0 = time.time()
    code_of = build_map()
    now = datetime.fromisoformat(os.environ["BUY_NOW"]) if os.environ.get("BUY_NOW") else datetime.now(KST)
    path = os.path.join(DATA, "buyers.json")
    old = None
    if not FULL and os.path.exists(path):
        try:
            old = json.load(open(path, encoding="utf-8"))
        except Exception:
            old = None
    since = os.environ.get("BUY_SINCE", "").strip() or month_add(now.strftime("%Y%m"), -36)
    val = {"age": {}, "res": {}}
    have = {"age": set(), "res": set()}                    # 이미 받은 달(빈 달 포함)
    if old and old.get("months"):
        mo = [m.replace("-", "") for m in old["months"]]
        for m in val:
            for c, f in old.get(m, {}).items():
                for i, v in unpack(f).items():
                    val[m].setdefault(c, {})[mo[i]] = v
            have[m] = set(old.get("done", {}).get(m, []))
    last = month_add(now.strftime("%Y%m"), -1)            # 지난달까지(이번 달은 아직 없다)
    want, ym = [], last
    while ym >= since:
        want.append(ym)
        ym = month_add(ym, -1)
    recent = set(want[:3])                                 # 최근 3달은 늦게 신고된 거래로 바뀌므로 다시 받는다
    skipped, got, stop = set(), {"age": 0, "res": 0}, False
    names = {}
    for m, (table, cls) in TABLES.items():
        names[m] = {x["ITM_ID"]: x["ITM_FULLNM"] for x in rone.fetch(table, kind="Itm") if x.get("ITM_TAG") == "그룹"}
    for ym in want:                                         # 최신 달부터
        for m, (table, cls) in TABLES.items():
            if ym in have[m] and ym not in recent:
                continue
            if time.time() - t0 > BUDGET:
                stop = True
                break
            rows = rone.fetch(table, ym, ym, cycle="MM", ITM_ID=100001)
            acc = {}                                         # 코드 → {옛/새: [건수…]}
            for r in rows:
                v = r.get("DTA_VAL")
                if v is None or r.get("CLS_NM") not in cls:
                    continue
                full = names[m].get(r.get("GRP_ID")) or r.get("GRP_FULLNM") or ""
                cs = code_of(full)
                if not cs:
                    skipped.add(full)
                    continue
                k = "old" if "(구)" in full else "new"
                for c in cs:
                    slot = acc.setdefault(c, {}).setdefault(k, [0] * len(cls))
                    slot[cls.index(r["CLS_NM"])] += int(round(float(v)))
            for c, d in acc.items():
                val[m].setdefault(c, {})[ym] = d.get("new") or d.get("old")
            if rows or ym not in recent:                     # 최근 달이 비어 있으면(아직 발표 전) 다음에 다시 본다
                have[m].add(ym)
            got[m] += 1
        if stop:
            break
    log("이번에 받은 달: 연령 %d · 거주지 %d%s" % (got["age"], got["res"], " (시간이 다 돼 나머지는 다음 실행에)" if stop else ""))
    months = sorted({ym for m in val for c in val[m] for ym in val[m][c] if ym >= since})
    if not months:
        sys.exit("::error::매입자 통계를 하나도 받지 못했습니다")
    out = {"asof": now.isoformat(timespec="seconds"), "months": [ym[:4] + "-" + ym[4:] for ym in months],
           "age_cls": TABLES["age"][1], "res_cls": TABLES["res"][1],
           "done": {m: sorted(x for x in have[m] if x >= since) for m in have}, "complete": not stop and all(set(want) <= have[m] | recent for m in have)}
    for m in val:
        enc = {}
        for c, d in sorted(val[m].items()):
            idx = [i for i, ym in enumerate(months) if ym in d]
            if not idx:
                continue
            enc[c] = [idx[0]] + [d.get(ym) for ym in months[idx[0]:]]
        out[m] = enc
    os.makedirs(DATA, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    leaf = [c for c in out["age"] if len(c) == 5]
    log("저장: 달 %d (%s~%s) · 연령 지역 %d(시군구 %d) · 거주지 지역 %d · %.0f초" % (len(months), out["months"][0], out["months"][-1], len(out["age"]), len(leaf), len(out["res"]), time.time() - t0))
    for c in ("00", "11230", "22060", "31014"):
        a = out["age"].get(c)
        if a:
            log("  ", c, out["months"][-1], "연령", unpack(a).get(len(months) - 1 - a[0] + a[0]), "거주지", unpack(out["res"].get(c, [0])).get(len(months) - 1))
    if skipped:
        log("맞출 지도 코드가 없는 지역 %d곳: %s" % (len(skipped), ", ".join(sorted(skipped)[:30])))


if __name__ == "__main__":
    main()
