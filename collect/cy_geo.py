#!/usr/bin/env python3
"""분양 단지(청약홈) 주소 → 좌표 (카카오 로컬) → data/cy_geo.json   지도 '청약' 층의 단지 표시에 쓴다.

data/cheongyak_full.json 의 단지마다 공급 위치(HSSPLY_ADRES)로 한 번만 찾는다.
 1) 주소 검색(공급 위치 그대로) → 2) '일원·일대·외 N필지·괄호'를 떼고 다시 → 3) 키워드 검색(시도 + 단지 이름)
찾은 좌표는 다시 묻지 않고, 못 찾은 단지는 두 번까지만 다시 해 본다.

환경 변수
  KAKAO_REST_KEY  카카오디벨로퍼스 REST API 키. 없으면 아무것도 하지 않고 끝난다.
  CYGEO_CALLS     한 번 실행에서 부를 수 있는 최대 횟수(기본 3000)
  CYGEO_BUDGET    한 번 실행에 쓰는 시간(초, 기본 420). 넘으면 찾은 데까지 저장하고 다음 실행에 이어 간다
  CYGEO_WORKERS   동시에 묻는 수(기본 6)
  CYGEO_ADDR_URL, CYGEO_KW_URL, CYGEO_DATA_DIR  시험용
키와 키가 들어간 주소는 출력하지 않는다.
"""
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("CYGEO_DATA_DIR") or HERE.parent / "data")
ADDR = os.environ.get("CYGEO_ADDR_URL") or "https://dapi.kakao.com/v2/local/search/address.json"
KW = os.environ.get("CYGEO_KW_URL") or "https://dapi.kakao.com/v2/local/search/keyword.json"
CALLS_MAX = int(os.environ.get("CYGEO_CALLS") or 3000)
TRIES_MAX = 2
BUDGET = float(os.environ.get("CYGEO_BUDGET") or 420)
WORKERS = max(1, int(os.environ.get("CYGEO_WORKERS") or 6))
calls = 0
LOCK = threading.Lock()
STOP = {"why": ""}


class Stop(Exception):
    pass


def ask(key, url, query):
    """(경도, 위도) 또는 None. 키 오류·한도는 Stop."""
    global calls
    q = urllib.parse.urlencode({"query": query, "size": 1})
    for attempt in range(3):
        with LOCK:
            if STOP["why"]:
                raise Stop(STOP["why"])
            if calls >= CALLS_MAX:
                raise Stop("이번 실행 호출 한도")
            calls += 1
        try:
            req = urllib.request.Request(url + "?" + q, headers={"Authorization": "KakaoAK " + key})
            with urllib.request.urlopen(req, timeout=15) as r:
                docs = json.loads(r.read().decode("utf-8", "replace")).get("documents") or []
            return (round(float(docs[0]["x"]), 5), round(float(docs[0]["y"]), 5)) if docs else None
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429):
                STOP["why"] = "HTTP %d" % e.code
                raise Stop(STOP["why"])
            if e.code == 400:
                return None
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1 + attempt * 2)
    return None


def trim(addr):
    a = re.sub(r"\([^)]*\)", " ", addr or "")
    a = re.split(r"\s(일원|일대|외\s*\d|번지\s*외|등\s*\d)", a)[0]
    a = re.sub(r"\s+(\S*블록|\S*BL|\S*-\d*BL|\S*지구\s*\S*블록)$", "", a.strip(), flags=re.I)
    a = re.sub(r"\s*번지", "", a)
    return re.sub(r"\s+", " ", a).strip()


def name_q(apt):
    n = re.sub(r"\s*\(?[A-Z]?\d+[-]?\d*\s*BL\)?|\s*\d+블록|\s*[A-Z]\d+(-\d+)?블록", "", apt.get("name") or "", flags=re.I)
    return ((apt.get("sido") or "") + " " + n).strip()


def find(key, apt):
    addr = apt.get("addr") or ""
    if addr:
        p = ask(key, ADDR, addr)
        if p:
            return p, "주소"
        t = trim(addr)
        if t and t != addr:
            p = ask(key, ADDR, t)
            if p:
                return p, "주소(다듬음)"
    if apt.get("name"):
        p = ask(key, KW, name_q(apt))
        if p:
            return p, "키워드"
    return None, ""


def main():
    key = (os.environ.get("KAKAO_REST_KEY") or "").strip()
    if not key:
        print("::warning::KAKAO_REST_KEY 가 없어 분양 단지 좌표 찾기를 건너뜁니다.", flush=True)
        return
    src = DATA / "cheongyak_full.json"
    if not src.exists():
        print("cheongyak_full.json 이 없어 건너뜁니다.", flush=True)
        return
    apts = json.loads(src.read_text(encoding="utf-8")).get("apt", [])
    gp = DATA / "cy_geo.json"
    geo = json.loads(gp.read_text(encoding="utf-8")) if gp.exists() else {}
    pos, miss = geo.get("pos", {}), geo.get("miss", {})
    todo = [a for a in apts if a.get("id") and a["id"] not in pos and miss.get(a["id"], 0) < TRIES_MAX and not a.get("minor")]
    todo.sort(key=lambda a: (miss.get(a["id"], 0), "" if a.get("kind") == "민영" else "1", -(int((a.get("notice") or "0").replace("-", "")))))
    print("분양 단지 좌표 · 단지 %d곳 중 좌표 있음 %d · 이번에 찾을 곳 %d" % (len(apts), len(pos), len(todo)), flush=True)
    how, found, fail, left = {}, 0, 0, 0
    end = time.time() + BUDGET

    def one(a):
        if STOP["why"] or time.time() > end:
            return a, None, None
        try:
            return (a,) + find(key, a)
        except Stop:
            return a, None, None

    with ThreadPoolExecutor(WORKERS) as ex:
        res = list(ex.map(one, todo))
    why = STOP["why"] or ("시간 한도 %d초" % BUDGET if time.time() > end else "")
    for a, p, k in res:
        if k is None:
            left += 1
            continue
        if p:
            pos[a["id"]] = list(p)
            miss.pop(a["id"], None)
            found += 1
            how[k] = how.get(k, 0) + 1
        else:
            miss[a["id"]] = miss.get(a["id"], 0) + 1
            fail += 1
    gp.write_text(json.dumps({"v": 1, "note": "청약홈 단지 번호 → [경도, 위도] (카카오 로컬)", "pos": pos, "miss": miss},
                             ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("분양 단지 좌표 끝 · 찾음 %d %s · 못 찾음 %d · 다음에 %d · 호출 %d회 · 좌표 있는 단지 %d%s"
          % (found, how, fail, left, calls, len(pos), (" · 멈춘 까닭: " + why) if why else ""), flush=True)


if __name__ == "__main__":
    main()
