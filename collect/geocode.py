#!/usr/bin/env python3
"""단지 주소 → 좌표 (카카오 로컬 주소 검색) → data/apt_geo.json

브이월드 지오코더는 해외 서버(GitHub 실행 환경)의 접속을 끊어서 쓰지 못했다(2026-12-18 확인).

실거래 수집(collect/trades.py)이 만든 data/apt/<지도 구역>.json 의 단지마다 좌표를 한 번만 찾는다.
도로명 주소로 먼저 찾고, 안 되면 지번 주소로 찾는다. 찾은 좌표는 다시 묻지 않는다.

환경 변수
  KAKAO_REST_KEY   카카오디벨로퍼스 REST API 키(앱의 카카오맵 사용 설정이 켜져 있어야 한다). 없으면 아무것도 하지 않고 끝난다.
  GEO_CALLS    한 번 실행에서 부를 수 있는 최대 횟수. 기본 8000.
  GEO_API_URL, GEO_DATA_DIR   시험용.

키와 키가 들어간 주소는 출력하지 않는다.
"""
import collections
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("GEO_DATA_DIR") or HERE.parent / "data")
URL = os.environ.get("GEO_API_URL") or "https://dapi.kakao.com/v2/local/search/address.json"
CALLS_MAX = int(os.environ.get("GEO_CALLS") or 8000)
TRIES_MAX = 2          # 못 찾은 단지는 두 번까지만 다시 해 본다
SIDO = {"11": "서울특별시", "26": "부산광역시", "27": "대구광역시", "28": "인천광역시", "12": "전남광주통합특별시", "30": "대전광역시",
        "31": "울산광역시", "36": "세종특별자치시", "41": "경기도", "43": "충청북도", "44": "충청남도", "51": "강원특별자치도",
        "52": "전북특별자치도", "47": "경상북도", "48": "경상남도", "50": "제주특별자치도"}
OLD_SIDO = {"광주": "광주광역시", "전남": "전라남도"}     # 지오코더가 새 이름을 모를 때를 위해

calls = 0
stop = ""
lock = threading.Lock()
kinds = collections.Counter()
errkinds = collections.Counter()


def ask(key, kind, address):
    """(경도, 위도) 또는 None(없음). 서버 오류는 예외."""
    global calls, stop
    q = urllib.parse.urlencode({"query": address, "analyze_type": "similar", "size": 1})
    err = ""
    for attempt in range(3):
        if stop:
            raise RuntimeError(stop)
        with lock:
            calls += 1
        try:
            req = urllib.request.Request(URL + "?" + q, headers={"Authorization": "KakaoAK " + key})
            with urllib.request.urlopen(req, timeout=15) as r:
                docs = json.loads(r.read().decode("utf-8", "replace")).get("documents") or []
        except urllib.error.HTTPError as e:
            body = e.read(300).decode("utf-8", "replace")
            if e.code in (401, 403, 429):                      # 키 오류, 카카오맵 사용 설정 꺼짐, 하루 한도
                with lock:
                    stop = stop or f"HTTP {e.code} {body[:160]}"
                raise RuntimeError(stop)
            if e.code == 400:
                return None
            err = f"HTTP {e.code}"
            time.sleep(1 + attempt * 2)
            continue
        except Exception as e:  # noqa: BLE001
            err = type(e).__name__
            time.sleep(1 + attempt * 2)
            continue
        if not docs:
            return None
        return round(float(docs[0]["x"]), 5), round(float(docs[0]["y"]), 5)
    raise OSError(err)


def find(key, names, apt):
    """names: [(시도, 시군구)] 후보. 도로명 → 지번 순서로 묻는다."""
    for sido, sgg in names:
        head = (sido + " " + sgg).strip()
        if apt.get("r"):
            p = ask(key, "road", f"{head} {apt['r']}")
            if p:
                kinds["도로명"] += 1
                return p
        if apt.get("u") and apt.get("j"):
            p = ask(key, "parcel", f"{head} {apt['u']} {apt['j']}")
            if p:
                kinds["지번"] += 1
                return p
    return None


def main():
    key = (os.environ.get("KAKAO_REST_KEY") or "").strip()
    if not key:
        print("::warning::KAKAO_REST_KEY 가 없어 단지 좌표 찾기를 건너뜁니다.", flush=True)
        return
    regions = json.loads((HERE / "regions.json").read_text(encoding="utf-8"))
    names = collections.defaultdict(list)
    for r in regions:
        sgg = "" if r["lawd"] == "36110" else r["name"]
        for g in [r["geo"]] + list((r.get("umd") or {}).values()):
            names[g].append((SIDO[r["lawd"][:2]], sgg))
            if r["sido"] in OLD_SIDO:
                names[g].append((OLD_SIDO[r["sido"]], sgg))
    gp = DATA / "apt_geo.json"
    geo = json.loads(gp.read_text(encoding="utf-8")) if gp.exists() else {"v": 1, "pos": {}, "miss": {}}
    pos, miss = geo["pos"], geo["miss"]
    todo, total = [], 0
    for p in sorted((DATA / "apt").glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        for a in d["apts"]:
            total += 1
            k = d["geo"] + "|" + a["id"]
            if k not in pos and miss.get(k, 0) < TRIES_MAX:
                todo.append((-a["c"], k, d["geo"], a))
    todo.sort(key=lambda t: (miss.get(t[1], 0), t[0]))                    # 처음 보는 단지, 거래 많은 단지부터
    room = max(0, CALLS_MAX // 2)                                       # 한 단지에 보통 한두 번 부른다
    batch = todo[:room]
    print(f"단지 좌표 찾기 시작 · 단지 {total:,}곳 중 좌표 있음 {len(pos):,} · 이번에 {len(batch):,}곳 (남은 {len(todo):,}곳)", flush=True)
    found = fail = errs = 0
    samples = []

    def one(t):
        _, k, g, a = t
        try:
            return k, a, find(key, names.get(g) or [("", "")], a), None
        except Exception as e:  # noqa: BLE001
            return k, a, None, str(e)[:80]

    with ThreadPoolExecutor(4) as ex:
        for k, a, p, err in ex.map(one, batch):
            if err is not None:
                errs += 1
                errkinds[err] += 1
                continue
            if p:
                pos[k] = list(p)
                miss.pop(k, None)
                found += 1
            else:
                miss[k] = miss.get(k, 0) + 1
                fail += 1
                if len(samples) < 8:
                    samples.append(f"{a['n']}({a['u']} {a['j']})")
    with gp.open("w", encoding="utf-8") as fh:
        fh.write('{"v":1,"note":"지도 구역|단지 번호 → [경도, 위도] (카카오 주소 검색)","pos":{\n')
        fh.write(",\n".join(json.dumps(k, ensure_ascii=False) + ":" + json.dumps(v, separators=(",", ":")) for k, v in sorted(pos.items())))
        fh.write('\n},"miss":' + json.dumps(miss, ensure_ascii=False, separators=(",", ":")) + "}\n")
    print(f"단지 좌표 찾기 끝 · 찾음 {found:,} ({dict(kinds)}) · 못 찾음 {fail:,} · 오류 {errs:,} · 호출 {calls:,}회 · 좌표 있는 단지 {len(pos):,}/{total:,}"
          + (f" · 멈춘 까닭: {stop}" if stop else ""), flush=True)
    if errkinds:
        print("  오류 종류: " + ", ".join(f"{k} {v}건" for k, v in errkinds.most_common(5)), flush=True)
    if samples:
        print("  못 찾은 단지 예: " + ", ".join(samples), flush=True)


if __name__ == "__main__":
    main()
