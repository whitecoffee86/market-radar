#!/usr/bin/env python3
"""국토부 아파트 매매 실거래가(상세) API: 전남광주통합특별시(2026-07-01)의 새 시군구 코드(12xxx)를 찾는다.

실행: Actions → 매일 수집 → Run workflow 에서 probe 를 켠다.  키와 주소는 출력하지 않는다.
찍는 것: 코드별 건수, 단지 번호 앞자리(옛 시군구 코드가 남아 있다), 법정동 이름(공개 자료).

앞선 시험(2026-12-17)에서 알게 된 것
  - 응답은 한 번에 0.5~1.5초. 열 번에 한두 번은 10초쯤 멈췄다가 연결이 끊긴다(부르는 속도와 무관). 다시 부르면 된다.
  - 코드가 바뀐 곳은 새 코드로 과거 달까지 나오고 옛 코드는 어느 달이든 0건이다
    (강원 51, 전북 52, 군위 27720, 부천 41192·41194·41196, 화성 41591·41593·41595·41597,
     인천 제물포구 28125·영종구 28155·서해구 28275·검단구 28290).
"""
import collections
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

URL = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
if "%" in key:
    key = urllib.parse.unquote(key)
if not key:
    print("키가 없습니다.")
    sys.exit(0)


def call(lawd, ym, rows=50):
    """(상태, totalCount, items) — 끊기면 두 번 더 부른다."""
    params = {"serviceKey": key, "LAWD_CD": lawd, "DEAL_YMD": ym, "pageNo": 1, "numOfRows": rows}
    st = ""
    for attempt in range(3):
        if attempt:
            time.sleep(1.5)
        try:
            with urllib.request.urlopen(urllib.request.Request(URL + "?" + urllib.parse.urlencode(params)), timeout=13) as r:
                root = ET.fromstring(r.read().decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001
            st = type(e).__name__
            continue
        code = (root.findtext(".//resultCode") or "").strip()
        if code not in ("000", "00"):
            st = f"결과코드 {code}"
            continue
        tc = (root.findtext(".//totalCount") or "0").strip()
        return "OK", int(tc) if tc.isdigit() else 0, [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
    return st, None, []


def scan(codes, ym):
    with ThreadPoolExecutor(4) as ex:
        return dict(zip(codes, ex.map(lambda c: call(c, ym), codes)))


codes = [str(c) for c in range(12100, 13000, 5)]
found = {}
for ym in ("202610", "202605"):
    todo = [c for c in codes if c not in found]
    res = scan(todo, ym)
    fails = [c for c, r in res.items() if r[0] != "OK"]
    for c, (st, tc, items) in res.items():
        if tc:
            pre = collections.Counter((x.get("aptSeq") or "").split("-")[0] for x in items)
            umd = collections.Counter((x.get("umdNm") or "").split()[0] for x in items)
            found[c] = (ym, tc, dict(pre.most_common(3)), [u for u, _ in umd.most_common(4)])
    print(f"== {ym[:4]}-{ym[4:]}: {len(todo)}개 확인 · 지금까지 거래 있는 코드 {len(found)}개 · 끝내 실패 {fails}", flush=True)
for c in sorted(found):
    ym, tc, pre, umd = found[c]
    print(f"  {c}: {ym} {tc}건 · 단지 번호 앞자리 {pre} · 동 {umd}", flush=True)
