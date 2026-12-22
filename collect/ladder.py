"""갈아타기·첫 집 사다리용 시군구 요약 → data/ladder.json

지도에서 '우리 분양가를 감당할 수 있는 사람이 어디에 많나'를 바로 칠하려면 시군구마다 단지 가격 목록이 있어야 한다.
단지 파일 250개를 다 받지 않도록 84㎡(전용 80~90㎡)만 골라 작게 묶는다.
  s: 매매 — 단지마다 최근 1년 마지막 거래가(백만원), 오름차순
  r: 전세 — 단지마다 최근 6개월 전세 보증금 중위(백만원), 오름차순
  세대수는 K-apt 와 이어진 단지만(없으면 0).

분양 수요가 '그 지역 사람'과 '외지 사람' 중 어디서 왔는지 보려고, 청약 1순위 접수를 거주 구분별로도 묶는다.
  cyres: 청약홈 단지 번호 → [해당지역, 기타경기, 기타지역] 1순위 접수 건수 (cheongyak_full.json 의 주택형별 줄을 더한 것)

data/ladder.json
  asof  : 만든 시각
  g     : {시군구 코드: [매매가[], 매매 단지 세대수[], 전세가[], 전세 단지 세대수[]]}
  cyres : {청약홈 단지 번호: [해당지역, 기타경기, 기타지역]}
"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("LADDER_DATA_DIR") or HERE.parent / "data")
NOW = datetime.now(timezone(timedelta(hours=9)))
CUT = int((NOW - timedelta(days=365)).strftime("%Y%m%d"))
LO, HI = 80, 90


def load(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def main():
    out = {}
    for f in sorted((DATA / "apt").glob("*.json")):
        geo = f.stem
        A = load(f) or {}
        K = (load(DATA / "apt_kapt" / f.name) or {}).get("apts") or {}
        R = (load(DATA / "rent_apt" / f.name) or {}).get("apts") or {}
        hh = {i: (v[0] or 0) for i, v in K.items()}
        s = []
        for a in A.get("apts") or []:
            ts = [t for t in a.get("t") or [] if LO <= t[0] < HI and t[2] >= CUT and t[3]]
            if ts:
                t = max(ts, key=lambda t: t[2])
                s.append((round(t[3] / 100), hh.get(a["id"], 0)))
        r = []
        for i, rows in R.items():
            rs = [x for x in rows if LO <= x[0] < HI and x[1] and x[2]]
            if rs:
                x = max(rs, key=lambda x: x[1])                     # 그 단지 84㎡대 중 계약이 가장 많은 면적
                r.append((round(x[2] / 100), hh.get(i, 0)))
        if len(s) < 4 and len(r) < 4:
            continue
        s.sort()
        r.sort()
        out[geo] = [[x[0] for x in s], [x[1] for x in s], [x[0] for x in r], [x[1] for x in r]]
    cyres = {}
    for a in (load(DATA / "cheongyak_full.json") or {}).get("apt") or []:
        r = {"01": 0, "03": 0, "02": 0}
        for c in a.get("cmpet") or []:
            if c.get("rank") == 1 and c.get("res") in r:
                r[c["res"]] += c.get("req") or 0
        if sum(r.values()):
            cyres[a["id"]] = [r["01"], r["03"], r["02"]]
    doc = {"asof": NOW.strftime("%Y-%m-%dT%H:%M"), "unit": "백만원", "g": out, "cyres": cyres}
    (DATA / "ladder.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n = sum(len(v[0]) for v in out.values()), sum(len(v[2]) for v in out.values())
    print(f"사다리 요약: 시군구 {len(out)}곳 · 매매 단지 {n[0]:,} · 전세 단지 {n[1]:,} · 청약 거주 구분 {len(cyres):,}곳", flush=True)


if __name__ == "__main__":
    main()
