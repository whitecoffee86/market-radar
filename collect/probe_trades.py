#!/usr/bin/env python3
"""국토부 아파트 매매 실거래가(상세) API를 어떤 속도로 불러야 끊기지 않는지 확인한다.

실행: Actions → 매일 수집 → Run workflow 에서 probe 를 켠다.  키와 주소는 출력하지 않는다.
찍는 것: 걸린 시간, 건수, 실패 횟수, 시군구 코드와 동 이름(공개 자료).

첫 시험(2026-12-17)에서 알게 된 것
  - 응답은 XML(기본)·JSON(_type=json) 둘 다 되고, 한 번에 0.5초쯤 걸린다.
  - 4개를 동시에 부르면 10초쯤 멈췄다가 연결이 끊기는 일이 잦다(RemoteDisconnected).
  - 코드가 바뀐 곳은 새 코드로 과거 달까지 나온다(강원 51, 전북 52, 군위 27720, 부천 41192·41194·41196,
    화성 41591·41593·41595·41597, 인천 제물포구 28125·서해구 28275·검단구 28290). 옛 코드는 0건.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

URL = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
if "%" in key:
    key = urllib.parse.unquote(key)
if not key:
    print("키가 없습니다.")
    sys.exit(0)


def call(lawd, ym, rows=1000, page=1):
    """(걸린 초, 상태, totalCount 또는 None, items)"""
    params = {"serviceKey": key, "LAWD_CD": lawd, "DEAL_YMD": ym, "pageNo": page, "numOfRows": rows}
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(urllib.request.Request(URL + "?" + urllib.parse.urlencode(params)), timeout=40) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        return time.monotonic() - t0, f"HTTP {e.code}", None, []
    except Exception as e:  # noqa: BLE001
        return time.monotonic() - t0, type(e).__name__, None, []
    el = time.monotonic() - t0
    try:
        root = ET.fromstring(raw.decode("utf-8", "replace"))
    except ET.ParseError:
        return el, "XML 해석 실패", None, []
    code = (root.findtext(".//resultCode") or "").strip()
    if code not in ("000", "00"):
        msg = (root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg") or "").strip()
        return el, f"결과코드 {code} {msg}", None, []
    tc = root.findtext(".//totalCount")
    items = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
    return el, "OK", int(tc) if tc and tc.strip().isdigit() else None, items


def batch(name, codes, ym, workers, pause=0.0, rows=1000):
    """codes 를 한 번씩 부르고, 실패한 것은 3초 뒤 한 번 다시 부른다."""
    t0 = time.monotonic()

    def one(c):
        if pause:
            time.sleep(pause)
        return c, call(c, ym, rows)

    if workers == 1:
        res = [one(c) for c in codes]
    else:
        with ThreadPoolExecutor(workers) as ex:
            res = list(ex.map(one, codes))
    el = time.monotonic() - t0
    fail = [(c, r) for c, r in res if r[1] != "OK"]
    oks = sorted(r[0] for _, r in res if r[1] == "OK")
    kinds = {}
    for _, r in fail:
        kinds[r[1]] = kinds.get(r[1], 0) + 1
    pos = [i for i, (c, r) in enumerate(res) if r[1] != "OK"]
    ftime = [round(r[0], 1) for _, r in fail]
    med = f"{oks[len(oks) // 2]:.2f}" if oks else "-"
    mx = f"{oks[-1]:.2f}" if oks else "-"
    print(f"[{name}] {len(codes)}회 · 전체 {el:.0f}초 · 실패 {len(fail)}회 {kinds} · 성공 응답 중앙 {med}초 최대 {mx}초 · 실패 위치 {pos} · 실패까지 걸린 초 {ftime}", flush=True)
    if fail:
        time.sleep(3)
        again = [(c, call(c, ym, rows)) for c, _ in fail]
        print(f"    3초 뒤 다시: 성공 {sum(1 for _, r in again if r[1] == 'OK')} / {len(again)}", flush=True)
    return res


regions = json.loads((Path(__file__).resolve().parent / "regions.json").read_text(encoding="utf-8"))
codes = [o["lawd"] for o in regions if o["lawd"] not in ("28110", "28140", "28260", "41590")]

print("== 1. 부르는 속도 ==")
batch("하나씩, 쉬지 않고", codes[0:40], "202610", 1)
batch("하나씩, 0.3초씩 쉬고", codes[40:80], "202610", 1, pause=0.3)
batch("둘씩 동시에", codes[80:120], "202610", 2)
batch("하나씩, 쉬지 않고(한 번 더)", codes[120:170], "202610", 1)
batch("하나씩, 100건씩", codes[170:200], "202610", 1, rows=100)

print("== 2. 큰 지역의 쪽 나눔 (분당구 2020-06, 1,575건) ==")
for rows in (1000, 500, 300):
    out = []
    for page in range(1, 1575 // rows + 2):
        el, st, tc, items = call("41135", "202006", rows, page)
        out.append(f"{page}쪽 {el:.1f}초 {st} {len(items)}건")
        if st != "OK":
            time.sleep(3)
            el, st, tc, items = call("41135", "202006", rows, page)
            out.append(f"  ↳다시 {el:.1f}초 {st} {len(items)}건")
    print(f"  {rows}건씩: " + " · ".join(out), flush=True)

print("== 3. 인천: 첫 시험에서 끊겼던 코드 다시 (영종구 찾기) ==")
cands = [str(c) for c in list(range(28100, 28125)) + list(range(28126, 28177)) + list(range(28201, 28237)) + list(range(28238, 28275)) + list(range(28276, 28290)) + list(range(28291, 28300))]
hits, fails = [], []
for c in cands:
    el, st, tc, items = call(c, "202610", 3)
    if st != "OK":
        time.sleep(2)
        el, st, tc, items = call(c, "202610", 3)
    if st != "OK":
        fails.append(c)
    elif tc:
        hits.append(f"{c}={tc}건({', '.join(sorted({x.get('umdNm', '') for x in items}))})")
print(f"  {len(cands)}개 확인 · 거래 있는 코드: " + (" · ".join(hits) or "없음") + f" · 끝내 실패 {fails}", flush=True)
for c in ("28245", "28710", "28720", "28110", "28140", "28260"):
    el, st, tc, items = call(c, "202610", 3)
    print(f"  {c}: {st} {tc}건 {sorted({x.get('umdNm', '') for x in items})}", flush=True)
