"""K-apt(공동주택관리정보시스템) 단지 기본 정보 → 세대수·동 수·사용승인일·시공사·난방

  1) 단지 목록(국토교통부_공동주택 단지 목록제공 서비스, AptListService4): 전국 단지코드·이름·법정동. 7일마다 새로.
  2) 단지 기본 정보(국토교통부_공동주택 기본 정보제공 서비스, AptBasisInfoServiceV5): 단지마다 한 번씩.
     하루 호출 한도가 있어 한 번에 KAPT_CALLS 번까지만 부르고, 받은 것은 data/kapt.json 에 쌓아 둔다(60일 지나면 다시).
  3) 실거래 단지(data/apt/<지도 구역>.json)와 잇기: 같은 시군구·법정동·지번이면 같은 단지, 아니면 이름이 가장 닮은 것.
     → data/apt_kapt/<지도 구역>.json {"apts": {실거래 단지 id: [세대수, 동 수, 사용승인일, 시공사, 난방, 단지코드]}}

활용신청 전이거나 한도를 넘으면 받은 데까지만 저장하고 끝낸다. 키는 출력하지 않는다.
"""
import datetime as dt
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
DATA = Path(os.environ.get("KAPT_DATA_DIR") or HERE.parent / "data")
KST = dt.timezone(dt.timedelta(hours=9))
LIST_URL = "https://apis.data.go.kr/1613000/AptListService4/getTotalAptList4"
BASS_URL = "https://apis.data.go.kr/1613000/AptBasisInfoServiceV6/getAphusBassInfoV6"
CALLS = int(os.environ.get("KAPT_CALLS") or 3000)
BUDGET = float(os.environ.get("KAPT_BUDGET") or 1200)        # 초
REFRESH_DAYS = 60
WORKERS = int(os.environ.get("KAPT_WORKERS") or 4)          # 기본 정보는 단지마다 한 번씩이라 4개씩 나란히 받는다(같은 시간에 약 4배)
LOCK = threading.Lock()
calls = 0


def log(*a):
    print(*a, flush=True)


def get_key():
    k = os.environ.get("DATA_GO_KR_KEY", "").strip()
    return urllib.parse.unquote(k) if "%" in k else k


class Stop(Exception):
    pass


def fetch(url, key, **q):
    global calls
    with LOCK:
        calls += 1
    q = {"serviceKey": key, "_type": "json", **q}
    for i in range(3):
        try:
            with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(q), timeout=40) as r:
                txt = r.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise Stop(f"HTTP {e.code} — 활용신청 승인 전이거나 키가 아직 이 API에 연결되지 않았습니다")
            if e.code == 429:
                raise Stop("HTTP 429 — 오늘 호출 한도를 넘었습니다")
            if i == 2:
                raise
            time.sleep(2 + i * 3)
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == 2:
                raise
            time.sleep(2 + i * 3)
    if "LIMITED_NUMBER_OF_SERVICE_REQUESTS" in txt:
        raise Stop("오늘 호출 한도를 넘었습니다")
    if "SERVICE_KEY_IS_NOT_REGISTERED" in txt or "SERVICE_ACCESS_DENIED" in txt:
        raise Stop("활용신청 승인 전입니다")
    j = json.loads(txt)
    body = (j.get("response") or {}).get("body") or j.get("body") or {}
    return body


def items_of(body):
    it = body.get("items")
    if isinstance(it, dict):
        it = it.get("item")
    if isinstance(it, dict):
        it = [it]
    if isinstance(body.get("item"), dict):      # 기본 정보는 item 하나로 오기도 한다
        it = [body["item"]]
    return it or []


# ── 1) 목록 ─────────────────────────────────────────────────────────────────
def load_list(key, old):
    if old.get("at") and (dt.datetime.now(KST) - dt.datetime.fromisoformat(old["at"])).days < 7 and old.get("rows"):
        return old
    rows, page = {}, 1
    while True:
        b = fetch(LIST_URL, key, pageNo=page, numOfRows=1000)
        its = items_of(b)
        for x in its:
            c = x.get("kaptCode")
            if c:
                rows[c] = [(x.get("kaptName") or "").strip(), x.get("bjdCode") or "", x.get("as3") or "", x.get("as4") or ""]
        total = int(b.get("totalCount") or 0)
        if not its or page * 1000 >= total:
            break
        page += 1
    log(f"  단지 목록 {len(rows):,}곳 (전국)")
    return {"at": dt.datetime.now(KST).isoformat(timespec="minutes"), "rows": rows}


# ── 2) 기본 정보 ─────────────────────────────────────────────────────────────
def num(v):
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return 0


def parse_bass(x):
    """→ [세대수, 동 수, 사용승인일(YYYYMMDD), 시공사, 난방, 지번 주소, 받은 날]"""
    hh = num(x.get("kaptdaCnt")) or num(x.get("hoCnt"))
    ud = re.sub(r"\D", "", str(x.get("kaptUsedate") or ""))[:8]
    bc = (x.get("kaptBcompany") or "").strip()
    bc = re.sub(r"\(주\)|주식회사|㈜", "", bc).strip()
    ht = (x.get("codeHeatNm") or "").strip()
    return [hh, num(x.get("kaptDongCnt")), ud, bc, ht, (x.get("kaptAddr") or "").strip(), dt.datetime.now(KST).strftime("%Y%m%d")]


# ── 3) 실거래 단지와 잇기 ─────────────────────────────────────────────────────
JIBUN = re.compile(r"(\S+(?:동|리|가|로\d*가?))\s+(산?\s?\d+(?:-\d+)?)")


def addr_key(addr, dong):
    """'서울특별시 서초구 서초동 1671-5 대림서초리시온' → ('서초동','1671-5')"""
    m = None
    for m2 in JIBUN.finditer(addr or ""):
        if not dong or m2.group(1) == dong:
            m = m2
            break
    if not m:
        return None
    return m.group(1), m.group(2).replace(" ", "")


def norm(n):
    n = re.sub(r"\(.*?\)|아파트|APT|apt|\s|제?\d+단지$", "", n or "")
    return n


def jib(j):
    j = (j or "").replace(" ", "")
    return re.sub(r"-0+$", "", j)


def match(apts, cands):
    """apts: 실거래 단지들(같은 시군구), cands: [(코드, 이름, 법정동, 지번, 사용연도)] → {실거래 id: 코드}"""
    by_lot = {}
    for c in cands:
        if c[2] and c[3]:
            by_lot.setdefault((c[2], jib(c[3])), []).append(c)
    out, used = {}, set()
    for a in apts:
        dong = (a.get("u") or "").split(" ")[-1]
        L = by_lot.get((dong, jib(a.get("j"))))
        if L:
            best = max(L, key=lambda c: (norm(c[1]) == norm(a["n"]), -abs((c[4] or 0) - (a.get("y") or 0))))
            out[a["id"]] = best[0]
            used.add(best[0])
    for a in apts:                                   # 지번이 안 맞으면: 같은 동, 이름이 서로 포함되고 준공 연도 2년 안
        if a["id"] in out:
            continue
        dong, na = (a.get("u") or "").split(" ")[-1], norm(a["n"])
        if len(na) < 2:
            continue
        best = None
        for c in cands:
            if c[0] in used or c[2] != dong:
                continue
            nc = norm(c[1])
            if not nc or not (na in nc or nc in na):
                continue
            if a.get("y") and c[4] and abs(a["y"] - c[4]) > 2:
                continue
            sc = (na == nc, -abs(len(na) - len(nc)))
            if best is None or sc > best[0]:
                best = (sc, c)
        if best:
            out[a["id"]] = best[1][0]
            used.add(best[1][0])
    return out


def main():
    key = get_key()
    if not key:
        log("DATA_GO_KR_KEY 없음 — 건너뜁니다")
        return 0
    t0 = time.time()
    lf, kf = DATA / "kapt_list.json", DATA / "kapt.json"
    old_list = json.loads(lf.read_text(encoding="utf-8")) if lf.exists() else {}
    K = json.loads(kf.read_text(encoding="utf-8")) if kf.exists() else {"v": 1, "info": {}}
    info = K.setdefault("info", {})
    stop = ""
    try:
        L = load_list(key, old_list)
        lf.write_text(json.dumps(L, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    except Stop as e:
        log(f"::warning::단지 목록: {e}")
        L = old_list
        stop = str(e)
    rows = L.get("rows") or {}
    today = dt.datetime.now(KST)
    todo = [c for c in rows if c not in info or (today - dt.datetime.strptime(info[c][6], "%Y%m%d").replace(tzinfo=KST)).days > REFRESH_DAYS]
    todo.sort(key=lambda c: (c in info, rows[c][1]))           # 아직 없는 것부터
    got = 0
    if not stop:
        halt = threading.Event()

        def one(c):
            if halt.is_set() or calls >= CALLS or time.time() - t0 > BUDGET:
                return None
            try:
                its = items_of(fetch(BASS_URL, key, kaptCode=c))
            except Stop as e:
                halt.set()
                return ("!", str(e))
            except Exception:                                   # 한 단지가 끝내 안 되면 건너뛰고 다음에
                return None
            return (c, parse_bass(its[0])) if its else None

        with ThreadPoolExecutor(WORKERS) as ex:
            for res in ex.map(one, todo):
                if not res:
                    continue
                if res[0] == "!":
                    if not stop:
                        stop = res[1]
                        log(f"::warning::기본 정보: {stop}")
                    continue
                info[res[0]] = res[1]
                got += 1
    K["at"] = today.isoformat(timespec="minutes")
    K["note"] = "단지코드 → [세대수, 동 수, 사용승인일, 시공사, 난방, 지번 주소, 받은 날]"
    kf.write_text(json.dumps(K, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    log(f"  기본 정보 이번에 {got:,}곳 · 모두 {len(info):,}/{len(rows):,}곳 · 호출 {calls:,}회" + (f" · 멈춤: {stop}" if stop else ""))

    # 실거래 단지와 잇기
    regions = json.loads((HERE / "regions.json").read_text(encoding="utf-8"))
    l2g = {r["lawd"]: r["geo"] for r in regions}
    cands = {}
    for c, r in rows.items():
        if c not in info:
            continue
        lawd = r[1][:5]
        dn = r[3] or r[2]                                   # 읍·면이면 리
        ak = addr_key(info[c][5], dn) or (dn, "")
        uy = int(info[c][2][:4]) if info[c][2][:4].isdigit() else 0
        cands.setdefault(lawd, []).append((c, r[0], ak[0] or dn, ak[1], uy))
    out_dir = DATA / "apt_kapt"
    out_dir.mkdir(parents=True, exist_ok=True)
    n_all = n_hit = 0
    for f in sorted((DATA / "apt").glob("*.json")):
        geo = f.stem
        try:
            A = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        by_lawd = {}
        for a in A.get("apts", []):
            by_lawd.setdefault(a["id"].split("-")[0], []).append(a)
        res = {}
        for lawd, apts in by_lawd.items():
            m = match(apts, cands.get(lawd, []))
            for aid, c in m.items():
                x = info[c]
                res[aid] = [x[0], x[1], x[2], x[3], x[4], c]
            n_all += len(apts)
            n_hit += len(m)
        (out_dir / f"{geo}.json").write_text(json.dumps({"v": 1, "geo": geo, "cols": ["세대수", "동 수", "사용승인일", "시공사", "난방", "K-apt 단지코드"], "apts": res},
                                                        ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    log(f"  실거래 단지와 이음: {n_hit:,}/{n_all:,}곳 ({n_hit / max(1, n_all) * 100:.0f}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
