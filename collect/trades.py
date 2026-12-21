#!/usr/bin/env python3
"""국토부 아파트 매매 실거래가(상세) 수집 → data/trades/ · data/apt/ · data/trades_*.json

공공데이터포털에서 "국토교통부_아파트 매매 실거래가 상세 자료" 활용신청이 되어 있어야 한다(청약홈과 같은 키).

받는 방식
  - 시군구 코드(collect/regions.json) × 계약월 단위로 부른다. 한 달은 252번쯤 부른다.
  - 매번: 최근 3개월을 다시 받는다(신고 기한이 계약 후 30일이고, 해제는 더 늦게 뜬다).
  - 남는 호출로: 아직 안 받은 달을 최근 → 과거 순서로 채우고, 다 채운 뒤에는 오래 안 본 달을 다시 본다.
  - 서버가 열 번에 한 번꼴로 10초쯤 멈췄다가 연결을 끊는다(2026-12-17 시험. 부르는 속도와는 무관했다).
    그래서 13초 안에 답이 없으면 끊고 다시 부르며, 네 개씩 동시에 부른다.
  - 행정구역이 바뀌면 옛 코드는 어느 달이든 0건이 되고 새 코드로 과거 달까지 나온다. regions.json 을 고치면
    이미 받은 달에는 새로 들어온 코드만 채워 넣는다. 받은 달 전체에서 0건인 코드는 실행 기록에 경고로 남긴다.

환경 변수
  DATA_GO_KR_KEY  공공데이터포털 인증키(Encoding·Decoding 어느 쪽이든 됨). 없으면 아무것도 하지 않고 끝난다.
  TR_SINCE        받기 시작할 계약월(YYYY-MM). 기본 2020-01.
  TR_CALLS        한 번 실행에서 부를 수 있는 최대 횟수. 기본 3000 (개발계정 하루 한도 안에서 하루 세 번 돌릴 수 있게).
  TR_BUDGET_MIN   한 번 실행에서 받는 데 쓸 시간(분). 기본 40.
  TR_WORKERS      동시에 부르는 수. 기본 4.
  TR_MODE         full(기본) 또는 backfill(안 받은 달만 채우고, 없으면 바로 끝남).
  TR_API_URL, TR_DATA_DIR, TR_ROWS, TR_TODAY, TR_WAITS   시험용(collect/test_trades.py).

키와 키가 들어간 주소는 어디에도 출력하지 않는다.
"""
import collections
import datetime as dt
import json
import os
import signal
import socket
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

KST = dt.timezone(dt.timedelta(hours=9))
HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("TR_DATA_DIR") or HERE.parent / "data")
URL = os.environ.get("TR_API_URL") or "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
SINCE = (os.environ.get("TR_SINCE") or "2020-01").replace("-", "")[:6]
CALLS_MAX = int(os.environ.get("TR_CALLS") or 3000)
BUDGET_MIN = float(os.environ.get("TR_BUDGET_MIN") or 40)
WORKERS = int(os.environ.get("TR_WORKERS") or 4)
TIMEOUT = 13               # 정상 응답은 길어야 7초, 멈춘 응답은 10초 뒤 끊긴다
MODE = os.environ.get("TR_MODE") or "full"
API_NAME = "아파트 매매 실거래가 상세 자료"    # 오류 안내에 쓰는 활용신청 이름(전월세 수집기가 바꿔 쓴다)
ROWS = int(os.environ.get("TR_ROWS") or 1000)
WAITS = [float(x) for x in (os.environ.get("TR_WAITS") or "1,3,8").split(",")]   # 실패했을 때 다시 부르기 전에 쉬는 초
RECENT = 3                 # 매번 다시 받는 최근 달 수
STALE_NEAR, STALE_FAR = 7, 45   # 최근 12개월은 7일, 그 전은 45일 넘게 안 봤으면 다시 본다
GIVE_UP = 12               # 연달아 이만큼 실패하면 서버가 멈춘 것으로 보고 그만둔다
NEW_DAYS, NEW_PER_DAY = 5, 600  # '새로 신고된 거래'는 최근 5일, 하루 600건까지 담는다(건수는 newCount 에 전부 센다)
PY = 3.3058
FLAG_CANCEL, FLAG_DIRECT, FLAG_REG = 1, 2, 4

calls = 0
retries = 0
stop = ""                  # 그만둔 까닭: limit(하루 한도) · down(서버 응답 없음)
fail_streak = 0
lock = threading.Lock()


def log(msg):
    print(msg, flush=True)


def now():
    t = os.environ.get("TR_TODAY")
    if t:
        return dt.datetime.fromisoformat(t).replace(tzinfo=KST)
    return dt.datetime.now(KST)


def get_key():
    k = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
    if "%" in k:                       # Encoding 키를 넣은 경우
        k = urllib.parse.unquote(k)
    return k


# ───────── API ─────────
class Stop(Exception):
    """하루 한도에 닿았거나 서버가 멈춰 더 부르지 않는다."""


def halt(why):
    global stop
    with lock:
        stop = stop or why
    raise Stop()


def call(key, lawd, ym, page):
    """한 쪽을 받아 (totalCount, items) 를 돌려준다. 끝내 안 되면 None."""
    global calls, retries, fail_streak
    full = URL + "?" + urllib.parse.urlencode({"serviceKey": key, "LAWD_CD": lawd, "DEAL_YMD": ym, "pageNo": page, "numOfRows": ROWS})
    why = ""
    for attempt in range(len(WAITS) + 1):
        if stop:
            raise Stop()
        if attempt:
            time.sleep(WAITS[attempt - 1])
        with lock:
            calls += 1
            retries += 1 if attempt else 0
        try:
            t0 = time.monotonic()
            with urllib.request.urlopen(urllib.request.Request(full), timeout=TIMEOUT) as r:
                buf = bytearray()
                while True:                               # 조금씩 오는 응답이 끝없이 이어지지 않게 전체 시간도 잰다
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    buf += chunk
                    if time.monotonic() - t0 > 60:
                        raise TimeoutError("응답이 60초를 넘김")
            root = ET.fromstring(buf.decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise SystemExit(f"::error::실거래 API 인증 거부({e.code}). 키와 '{API_NAME}' 활용신청을 확인하세요.")
            if e.code == 429:
                halt("limit")
            why = f"HTTP {e.code}"
            continue
        except Exception as e:  # noqa: BLE001  (연결 끊김, 시간 초과, 깨진 응답)
            why = type(e).__name__
            continue
        code = (root.findtext(".//resultCode") or root.findtext(".//returnReasonCode") or "").strip()
        if code in ("000", "00"):
            with lock:
                fail_streak = 0
            tc = (root.findtext(".//totalCount") or "0").strip()
            return int(tc) if tc.isdigit() else 0, [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
        msg = (root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg") or "").strip()
        if code == "22" or "LIMITED_NUMBER" in msg:
            halt("limit")
        if code in ("30", "31", "32", "20") or "SERVICE_KEY" in msg or "SERVICE_ACCESS_DENIED" in msg:
            raise SystemExit(f"::error::실거래 API가 키를 받지 않습니다(결과코드 {code} {msg}). '{API_NAME}' 활용신청 승인 여부를 확인하세요.")
        if code == "03" or "NODATA" in msg:          # 자료 없음
            with lock:
                fail_streak = 0
            return 0, []
        why = f"결과코드 {code} {msg}"
    with lock:
        fail_streak += 1
        streak = fail_streak
    log(f"  (실패) {lawd} {ym} {page}쪽: {why}")
    if streak >= GIVE_UP:
        halt("down")
    return None


def to_int(s, default=0):
    try:
        return int(str(s).replace(",", "").strip())
    except ValueError:
        return default


def parse(it, ym):
    """API 한 건 → (단지 정보, 거래 한 줄). 쓸 수 없는 건은 None."""
    amt = to_int(it.get("dealAmount"), -1)
    try:
        area = round(float(it.get("excluUseAr") or 0), 2)
    except ValueError:
        area = 0.0
    if amt <= 0 or area <= 0:
        return None
    mo, day = to_int(it.get("dealMonth"), int(ym[4:])), to_int(it.get("dealDay"), 1)
    name, umd, jibun = it.get("aptNm") or "", it.get("umdNm") or "", it.get("jibun") or ""
    seq = it.get("aptSeq") or f"{it.get('sggCd') or ''}-{umd}-{jibun}-{name}"
    road = it.get("roadNm") or ""
    if road:
        b, s = to_int(it.get("roadNmBonbun")), to_int(it.get("roadNmBubun"))
        road += (f" {b}" if b else "") + (f"-{s}" if s else "")
    flag = (FLAG_CANCEL if (it.get("cdealType") or "").strip() else 0) | (FLAG_DIRECT if it.get("dealingGbn") == "직거래" else 0) \
        | (FLAG_REG if (it.get("rgstDate") or "").strip() else 0)
    meta = [name, umd, jibun, to_int(it.get("buildYear")), road]
    return seq, meta, (seq, mo * 100 + day, area, to_int(it.get("floor")), amt, flag)


def fetch_lawd(key, lawd, ym):
    """한 시군구·한 달의 모든 쪽. 끝내 안 되면 None."""
    items, page = [], 1
    while True:
        got = call(key, lawd, ym, page)
        if got is None:
            return None
        total, chunk = got
        items += chunk
        if len(items) >= total or not chunk:
            return items
        page += 1


# ───────── 저장소: data/trades/<지도 구역>/<연도>.json ─────────
class Store:
    def __init__(self):
        self.cache, self.dirty = {}, set()

    def path(self, geo, year):
        return DATA / "trades" / geo / f"{year}.json"

    def get(self, geo, year):
        k = (geo, year)
        if k not in self.cache:
            p = self.path(geo, year)
            apts, rows = {}, []
            if p.exists():
                d = json.loads(p.read_text(encoding="utf-8"))
                ids = [a[0] for a in d["apts"]]
                apts = {a[0]: a[1:] for a in d["apts"]}
                rows = [(ids[r[0]], r[1], r[2], r[3], r[4], r[5]) for r in d["rows"]]
            self.cache[k] = {"apts": apts, "rows": rows}
        return self.cache[k]

    def set_month(self, geo, ym, metas, rows):
        """그 달의 거래를 새로 받은 것으로 바꾸고, 전에 없던 거래를 돌려준다."""
        f = self.get(geo, int(ym[:4]))
        mo = int(ym[4:])
        old = [r for r in f["rows"] if r[1] // 100 == mo]
        seen = collections.Counter(r[:5] for r in old)
        fresh = []
        for r in rows:
            if seen[r[:5]] > 0:
                seen[r[:5]] -= 1
            else:
                fresh.append(r)
        if sorted(old) != sorted(rows) or any(f["apts"].get(k) != v for k, v in metas.items()):
            f["rows"] = [r for r in f["rows"] if r[1] // 100 != mo] + rows
            f["apts"].update(metas)
            self.dirty.add((geo, int(ym[:4])))
        return fresh

    def flush(self, keep_year=None):
        for geo, year in sorted(self.dirty):
            f = self.cache[(geo, year)]
            rows = sorted(f["rows"], key=lambda r: (r[1], r[0], r[2], r[3], r[4], r[5]))
            ids = sorted({r[0] for r in rows})
            idx = {a: i for i, a in enumerate(ids)}
            p = self.path(geo, year)
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("w", encoding="utf-8") as fh:
                fh.write('{"v":1,"geo":"%s","year":%d,"cols":["단지","월일","전용㎡","층","만원","표시(1 해제·2 직거래·4 등기)"],\n"apts":[\n' % (geo, year))
                fh.write(",\n".join(json.dumps([a] + f["apts"].get(a, ["", "", "", 0, ""]), ensure_ascii=False, separators=(",", ":")) for a in ids))
                fh.write('\n],\n"rows":[\n')
                fh.write(",\n".join("[%d,%d,%s,%d,%d,%d]" % (idx[r[0]], r[1], ("%.2f" % r[2]).rstrip("0").rstrip("."), r[3], r[4], r[5]) for r in rows))
                fh.write("\n]}\n")
        self.dirty.clear()
        for k in [k for k in self.cache if k[1] != keep_year]:
            del self.cache[k]


# ───────── 달 고르기 ─────────
def month_list(since, today):
    out, y, m = [], int(since[:4]), int(since[4:])
    while (y, m) <= (today.year, today.month):
        out.append(f"{y}{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def plan(state, today):
    months = month_list(SINCE, today)
    done = state["months"]
    recent = months[-RECENT:][::-1] if MODE == "full" else []
    broken = [m for m in reversed(months) if m in done and done[m].get("miss")]
    never = [m for m in reversed(months) if m not in done]
    stale = []
    if MODE == "full":
        for i, m in enumerate(reversed(months)):
            if m in done and not done[m].get("miss"):
                age = (today - dt.datetime.fromisoformat(done[m]["at"])).days
                if age >= (STALE_NEAR if i < 12 else STALE_FAR):
                    stale.append((done[m]["at"], m))
        stale = [m for _, m in sorted(stale)]
    out = []
    for m in recent + broken + never + stale:
        if m not in out:
            out.append(m)
    return out, months


# ───────── 요약: 단지 목록, 최근 신고가, 월별 거래량 ─────────
def summarize(regions, months, today, fresh_keys):
    geos = sorted({g for r in regions for g in [r["geo"]] + list((r.get("umd") or {}).values())})
    year_ago = (today - dt.timedelta(days=365)).strftime("%Y%m%d")
    recent_from = (today - dt.timedelta(days=45)).strftime("%Y%m%d")
    midx = {m: i for i, m in enumerate(months)}
    stats, index, highs, fresh_out = {}, [], [], []
    n_rows = n_apts = 0
    (DATA / "apt").mkdir(parents=True, exist_ok=True)
    for geo in geos:
        d = DATA / "trades" / geo
        apts, by = {}, collections.defaultdict(list)            # by[(단지, 면적대)] = [(yyyymmdd, 만원, 층, 표시, 전용)]
        cnt = [[0, 0] for _ in months]
        ppy = [[] for _ in months]
        nh = [0] * len(months)                                   # 달마다 신고가(그때까지의 최고가를 넘은 거래) 건수
        for p in sorted(d.glob("*.json")) if d.exists() else []:
            f = json.loads(p.read_text(encoding="utf-8"))
            year = f["year"]
            ids = [a[0] for a in f["apts"]]
            for a in f["apts"]:
                apts[a[0]] = a[1:]
            for ai, md, area, fl, amt, flag in f["rows"]:
                ymd = year * 10000 + md
                mi = midx.get(str(ymd // 100))
                if mi is not None:
                    cnt[mi][1 if flag & FLAG_CANCEL else 0] += 1
                    if not flag & FLAG_CANCEL:
                        ppy[mi].append(amt / area * PY)
                by[(ids[ai], int(area))].append((ymd, amt, fl, flag, area))
                n_rows += 1
        if not by:                                               # 거래가 없는 구역도 빈 파일을 둔다(화면이 없는 파일을 찾지 않게)
            (DATA / "apt" / f"{geo}.json").write_text('{"v":1,"geo":"%s","years":[],"apts":[]}\n' % geo, encoding="utf-8")
            continue
        stats[geo] = [[c[0], c[1], round(statistics.median(v)) if v else 0] for c, v in zip(cnt, ppy)]
        per = collections.defaultdict(list)
        for (seq, typ), lst in by.items():
            live = sorted(x for x in lst if not x[3] & FLAG_CANCEL)
            if not live:
                continue
            last = live[-1]
            top = max(live, key=lambda x: (x[1], x[0]))
            is_high = len(live) >= 3 and last[1] >= top[1]
            per[seq].append([typ, len(live), last[0], last[1], last[2], top[1], top[0], sum(1 for x in live if str(x[0]) >= year_ago), 1 if is_high else 0])
            meta = apts.get(seq, ["", "", "", 0, ""])
            if len(live) >= 3:
                prev_top = 0
                for k, x in enumerate(live):                     # 계약일 순서로 보며 그때까지의 최고가를 넘은 거래
                    if x[1] > prev_top and prev_top:
                        if str(x[0]) >= recent_from:
                            highs.append([x[0], geo, seq, meta[0], meta[1], typ, x[4], x[2], x[1], prev_top])
                        if k >= 2:                               # 앞선 거래가 2건 넘게 있어야 신고가로 센다
                            mi = midx.get(str(x[0] // 100))
                            if mi is not None:
                                nh[mi] += 1
                    prev_top = max(prev_top, x[1])
            for x in lst:
                k = (geo, seq, x[0] % 10000, x[4], x[2], x[1], x[0] // 10000)
                if k in fresh_keys and not x[3] & FLAG_CANCEL:
                    fresh_out.append([x[0], geo, seq, meta[0], meta[1], typ, x[4], x[2], x[1], 1 if (len(live) >= 3 and x[1] >= top[1] and not x[3] & FLAG_CANCEL) else 0])
        for i, row in enumerate(stats[geo]):
            row.append(nh[i])
        out = []
        for seq, types in per.items():
            types.sort(key=lambda t: -t[1])
            meta = apts.get(seq, ["", "", "", 0, ""])
            out.append({"id": seq, "n": meta[0], "u": meta[1], "j": meta[2], "y": meta[3], "r": meta[4], "c": sum(t[1] for t in types), "t": types})
            index.append([seq, meta[0], geo, meta[1], meta[3], sum(t[1] for t in types)])
        out.sort(key=lambda a: (-max(t[2] for t in a["t"]), a["n"]))
        n_apts += len(out)
        years = sorted(int(p.stem) for p in d.glob("*.json"))
        with (DATA / "apt" / f"{geo}.json").open("w", encoding="utf-8") as fh:
            fh.write('{"v":1,"geo":"%s","years":%s,"cols":["면적대","건수","최근 계약일","최근 만원","최근 층","최고 만원","최고 계약일","최근 1년 건수","최근 거래가 최고가"],\n"apts":[\n' % (geo, json.dumps(years)))
            fh.write(",\n".join(json.dumps(a, ensure_ascii=False, separators=(",", ":")) for a in out))
            fh.write("\n]}\n")
    highs.sort(key=lambda h: (-h[0], -h[8]))
    return stats, index, highs[:300], fresh_out, n_rows, n_apts


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def main():
    key = get_key()
    if not key:
        log("::warning::DATA_GO_KR_KEY 가 없어 실거래 수집을 건너뜁니다.")
        return
    socket.setdefaulttimeout(45)
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(SystemExit("::error::실거래 수집이 제한 시간을 넘겨 멈췄습니다.")))
        signal.alarm(int((BUDGET_MIN + 20) * 60))
    today = now()
    regions = json.loads((HERE / "regions.json").read_text(encoding="utf-8"))
    sp = DATA / "trades_state.json"
    state = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {"v": 1, "months": {}, "log": []}
    targets = {r["lawd"]: {r["geo"]} | set((r.get("umd") or {}).values()) for r in regions}
    cur_codes = sorted(targets)
    prev_codes = state.get("codes")
    if prev_codes is None and state["months"]:
        prev_codes = [c for c in cur_codes if not c.startswith("12")]   # 2026-12-17 첫 수집 때는 전남광주(12xxx) 코드가 표에 없었다
    added = sorted(set(cur_codes) - set(prev_codes or cur_codes))
    if added:                                                    # 코드 표에 새로 들어온 시군구는 이미 받은 달에도 채워 넣는다
        for d in state["months"].values():
            d["miss"] = sorted(set(d.get("miss") or []) | set(added))
        log(f"시군구 코드 {len(added)}개가 새로 들어왔습니다. 받아 둔 {len(state['months'])}개월에 이 코드만 채워 넣습니다.")
    state["codes"] = cur_codes
    todo, months = plan(state, today)
    if MODE == "backfill" and not any(m not in state["months"] or state["months"][m].get("miss") for m in months):
        log("채울 달이 없습니다. 끝.")
        return
    log(f"실거래 수집 시작 · {SINCE[:4]}-{SINCE[4:]}부터 {len(months)}개월 중 {sum(1 for m in months if m in state['months'] and not state['months'][m].get('miss'))}개월 보유 · 이번 순서 앞쪽: {todo[:8]}")
    store, t0 = Store(), time.monotonic()
    fresh_keys, did, n_fresh_total = set(), [], 0
    recent = set(months[-RECENT:]) if MODE == "full" else set()
    seen_rows, full_months = collections.Counter(), 0
    for ym in todo:
        had = state["months"].get(ym)
        had_miss = set((had or {}).get("miss") or []) & set(cur_codes)
        part = bool(had and had_miss and ym not in recent)       # 받아 둔 달에서 빠진 시군구만 다시 받는다
        if part:                                                 # 빠진 코드와 같은 지도 구역에 담기는 코드까지
            codes = set(had_miss)
            while True:
                geos = set().union(*(targets[c] for c in codes))
                wider = {c for c in cur_codes if targets[c] & geos}
                if wider == codes:
                    break
                codes = wider
        else:
            codes = set(cur_codes)
        regs = [r for r in regions if r["lawd"] in codes]
        if calls + int(len(regs) * 1.2) > CALLS_MAX:             # 다시 부르는 몫까지 남아 있어야 시작한다
            log(f"호출 한도({CALLS_MAX})에 가까워 여기서 멈춥니다.")
            break
        if (time.monotonic() - t0) / 60 > BUDGET_MIN:
            log(f"시간 한도({BUDGET_MIN:.0f}분)에 닿아 여기서 멈춥니다.")
            break
        if store.cache and next(iter(store.cache))[1] != int(ym[:4]):
            store.flush()
        got, miss, tm, r0 = {}, [], time.monotonic(), retries
        with ThreadPoolExecutor(WORKERS) as ex:
            futs = [(r["lawd"], ex.submit(fetch_lawd, key, r["lawd"], ym)) for r in regs]
            for lawd, fu in futs:
                try:
                    items = fu.result()
                except Stop:
                    continue
                if items is None:
                    miss.append(lawd)
                else:
                    got[lawd] = items
        if stop:
            log(f"::warning::{ym} 도중에 멈춥니다: " + ("하루 호출 한도에 닿았습니다." if stop == "limit" else "서버가 계속 응답하지 않습니다.") + " 받은 데까지 저장하고 다음 실행에서 잇습니다.")
            break
        # 지도 구역별로 묶는다. 한 구역에 속한 코드가 하나라도 빠지면 그 구역의 이번 달은 건드리지 않는다.
        geo_rows, geo_meta, geo_bad = collections.defaultdict(list), collections.defaultdict(dict), set()
        for r in regs:
            if r["lawd"] in miss:
                geo_bad |= targets[r["lawd"]]
                continue
            for it in got[r["lawd"]]:
                p = parse(it, ym)
                if not p:
                    continue
                seq, meta, row = p
                g = (r.get("umd") or {}).get(meta[1].split()[0] if meta[1] else "", r["geo"])
                geo_rows[g].append(row)
                geo_meta[g][seq] = meta
        n_rows = n_fresh = 0
        all_geos = set().union(*(targets[r["lawd"]] for r in regs))
        bad_before = set().union(set(), *(targets[c] for c in had_miss))
        for g in sorted(all_geos - geo_bad):
            fresh = store.set_month(g, ym, geo_meta.get(g, {}), geo_rows.get(g, []))
            n_rows += len(geo_rows.get(g, []))
            if had and g not in bad_before:                      # 전에 받아 둔 달이어야 '새로 신고된 거래'라고 할 수 있다
                n_fresh += len(fresh)
                for x in fresh:
                    fresh_keys.add((g, x[0], x[1], x[2], x[3], x[4], int(ym[:4])))
        if part:
            state["months"][ym]["rows"] = had.get("rows", 0) + n_rows
            state["months"][ym].pop("miss", None)
        else:
            state["months"][ym] = {"at": today.isoformat(timespec="minutes"), "rows": n_rows}
            full_months += 1
            for r in regs:
                seen_rows[r["lawd"]] += len(got.get(r["lawd"]) or [])
        if miss:
            state["months"][ym]["miss"] = sorted(miss)
        did.append(ym)
        n_fresh_total += n_fresh
        log(f"  {ym[:4]}-{ym[4:]}: " + (f"빠진 시군구 {len(regs)}곳 채움 · " if part else "") + f"{n_rows:,}건" + (" · 처음 받음" if not had else "" if part else f" · 새로 신고 {n_fresh:,}건")
            + (f" · 못 받은 코드 {len(miss)}개" if miss else "") + f" · {time.monotonic() - tm:.0f}초 · 다시 부름 {retries - r0}회 · 누적 호출 {calls}")
    zero = sorted(c for c in cur_codes if full_months >= 3 and not seen_rows[c])
    if zero:                                                     # 행정구역이 바뀌어 코드가 죽으면 여기서 드러난다
        names = {r["lawd"]: f"{r['sido']} {r['name']}" for r in regions}
        log("::warning::이번에 받은 달 전체에서 거래가 0건인 시군구 코드: " + ", ".join(f"{c} {names[c]}" for c in zero) + ". 아파트가 드문 군이 아니라면 코드가 바뀐 것일 수 있습니다.")
    store.flush()

    stats, index, highs, fresh_out, n_rows, n_apts = summarize(regions, months, today, fresh_keys)
    day = today.strftime("%Y-%m-%d")
    rp = DATA / "trades_recent.json"
    old_new, counts = [], {}
    cut = (today - dt.timedelta(days=NEW_DAYS - 1)).strftime("%Y-%m-%d")
    if rp.exists():
        try:
            old = json.loads(rp.read_text(encoding="utf-8"))
            old_new = [x for x in old.get("new", []) if x[0] >= cut]
            counts = {k: v for k, v in (old.get("newCount") or {}).items() if k >= cut}
        except (ValueError, KeyError, TypeError):
            old_new, counts = [], {}
    fresh_out.sort(key=lambda x: (-x[9], -x[8]))                 # 최고가 먼저, 그다음 금액 큰 순서
    todays = ([[day] + x for x in fresh_out] + [x for x in old_new if x[0] == day])[:NEW_PER_DAY]
    counts[day] = counts.get(day, 0) + len(fresh_out)
    write_json(rp, {"v": 1, "asof": today.isoformat(timespec="minutes"),
                    "colsHigh": ["계약일", "지도 구역", "단지", "단지명", "동", "면적대", "전용㎡", "층", "만원", "직전 최고 만원"],
                    "colsNew": ["알게 된 날", "계약일", "지도 구역", "단지", "단지명", "동", "면적대", "전용㎡", "층", "만원", "최고가 여부"],
                    "high": highs, "newCount": counts, "new": todays + [x for x in old_new if x[0] != day]})
    write_json(DATA / "trade_stats.json", {"v": 1, "months": months, "cols": ["거래 건수", "해제 건수", "3.3㎡당 중위 만원(전용 기준)", "신고가 건수(그때까지 최고가를 넘은 거래)"], "geo": stats})
    with (DATA / "apt_index.json").open("w", encoding="utf-8") as fh:
        fh.write('{"v":1,"cols":["단지","단지명","지도 구역","동","준공","거래 건수"],"apts":[\n')
        fh.write(",\n".join(json.dumps(a, ensure_ascii=False, separators=(",", ":")) for a in sorted(index, key=lambda a: (a[2], a[1]))))
        fh.write("\n]}\n")
    have = [m for m in months if m in state["months"]]
    since_have = None
    for m in reversed(months):                                   # 이번 달부터 거슬러 올라가며 끊기지 않고 받은 데까지
        if m not in state["months"]:
            break
        since_have = m
    state["since"] = SINCE
    state["log"] = (state.get("log") or [])[-13:] + [{"at": today.isoformat(timespec="minutes"), "mode": MODE, "calls": calls, "months": did, "new": n_fresh_total, "stop": stop}]
    write_json(sp, state)
    write_json(DATA / "trades_meta.json", {"asof": today.isoformat(timespec="minutes"), "since": SINCE, "from": since_have, "monthsDone": len(have),
                                           "monthsAll": len(months), "trades": n_rows, "apts": n_apts, "new": n_fresh_total, "stop": stop, "zeroCodes": zero})
    log(f"실거래 수집 끝 · 이번에 {len(did)}개월 · 호출 {calls}회 · 보유 {len(have)}/{len(months)}개월 · 거래 {n_rows:,}건 · 단지 {n_apts:,}곳 · 새로 신고 {n_fresh_total:,}건"
        + (f" · 멈춘 까닭 {stop}" if stop else ""))


if __name__ == "__main__":
    main()
