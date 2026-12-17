#!/usr/bin/env python3
"""국토부 아파트 매매 실거래가(상세) API가 어떻게 답하는지 확인한다.

실행: Actions → 매일 수집 → Run workflow 에서 probe 를 켠다.  키와 주소는 출력하지 않는다.
찍는 것: 걸린 시간, 건수, 항목 이름, 시군구 코드별 건수(공개 자료). 표본 거래 1건의 값도 찍는다(신고된 공개 자료).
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


def call(lawd, ym, rows=1, page=1, extra=None):
    """(걸린 초, 상태, 정보 dict, items) — 실패해도 예외를 내지 않는다."""
    params = {"serviceKey": key, "LAWD_CD": lawd, "DEAL_YMD": ym, "pageNo": page, "numOfRows": rows}
    params.update(extra or {})
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(params))
        with urllib.request.urlopen(req, timeout=40) as r:
            raw = r.read()
            ctype = r.headers.get("Content-Type", "")
            status = r.status
    except urllib.error.HTTPError as e:
        body = e.read(300).decode("utf-8", "replace").replace(key, "***")
        return time.monotonic() - t0, f"HTTP {e.code}", {"body": body}, []
    except Exception as e:  # noqa: BLE001
        return time.monotonic() - t0, f"실패 {type(e).__name__}", {}, []
    el = time.monotonic() - t0
    info = {"bytes": len(raw), "ctype": ctype}
    text = raw.decode("utf-8", "replace")
    if not text.lstrip().startswith("<"):
        info["head"] = text[:200].replace(key, "***")
        return el, f"HTTP {status} (XML 아님)", info, []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        info["head"] = text[:200].replace(key, "***")
        return el, f"HTTP {status} (XML 해석 실패)", info, []
    info["root"] = root.tag
    for tag in ("resultCode", "resultMsg", "totalCount", "numOfRows", "pageNo", "errMsg", "returnAuthMsg", "returnReasonCode"):
        v = root.findtext(".//" + tag)
        if v is not None:
            info[tag] = v.strip()
    items = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
    return el, f"HTTP {status}", info, items


def show(name, res, fields=False):
    el, st, info, items = res
    print(f"[{name}] {el:.1f}초 · {st} · {info} · item {len(items)}건", flush=True)
    if fields and items:
        print("    항목: " + ", ".join(items[0].keys()), flush=True)


def total(res):
    try:
        return int(res[2].get("totalCount", "0"))
    except ValueError:
        return -1


print("== 1. 기본 ==")
r = call("11680", "202611", 1)
show("강남구 2026-11, 1건", r, fields=True)
if r[3]:
    print("    표본 1건: " + json.dumps(r[3][0], ensure_ascii=False), flush=True)
if not r[3] and total(r) <= 0:
    r0 = call("11680", "202410", 1)
    show("강남구 2024-10, 1건", r0, fields=True)
show("JSON 요청(_type=json)", call("11680", "202611", 1, extra={"_type": "json"}))

print("== 2. 쪽 나눔 ==")
big = call("41135", "202006", 1000)
show("분당구 2020-06, 1000건 1쪽", big)
show("분당구 2020-06, 1000건 2쪽", call("41135", "202006", 1000, page=2))
show("분당구 2020-06, 5000건", call("41135", "202006", 5000))
show("끝을 넘긴 쪽", call("41135", "202006", 1000, page=9))
if big[3]:
    from collections import Counter
    for f in ("cdealType", "dealingGbn", "slerGbn", "buyerGbn", "landLeaseholdGbn"):
        print(f"    {f} 값: {dict(Counter(x.get(f, '(없음)') for x in big[3]).most_common(6))}", flush=True)
    print(f"    aptSeq 빈 값 {sum(1 for x in big[3] if not x.get('aptSeq'))}건 · rgstDate 있는 값 {sum(1 for x in big[3] if x.get('rgstDate'))}건 · aptDong 있는 값 {sum(1 for x in big[3] if x.get('aptDong'))}건", flush=True)
    keys = Counter((x.get("aptSeq"), x.get("dealYear"), x.get("dealMonth"), x.get("dealDay"), x.get("excluUseAr"), x.get("floor"), x.get("dealAmount")) for x in big[3])
    print(f"    (단지·계약일·면적·층·금액)이 같은 거래 묶음: {sum(1 for v in keys.values() if v > 1)}개", flush=True)

print("== 3. 코드가 바뀐 곳: 옛 코드와 새 코드 ==")
for label, pairs in (
    ("춘천 2022-01", ("42110", "51110")), ("춘천 2026-10", ("42110", "51110")),
    ("전주 완산 2023-01", ("45111", "52111")), ("전주 완산 2026-10", ("45111", "52111")),
    ("군위 2022-01", ("47720", "27720")), ("군위 2026-10", ("47720", "27720")),
    ("부천 2023-01", ("41190", "41192", "41194", "41196", "41195", "41197", "41199")),
    ("부천 2026-10", ("41190", "41192", "41194", "41196")),
    ("세종 2026-10", ("36110", "36000")),
):
    ym = label.split()[-1].replace("-", "")
    print(f"  {label}: " + " · ".join(f"{c}={total(call(c, ym, 1))}" for c in pairs), flush=True)

print("== 4. 화성·인천: 새 구 코드 찾기 ==")


def scan(codes, ym):
    """건수가 있는 코드와 설명을 돌려준다."""
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda c: (c, call(c, ym, 3)), codes))
    hit, desc = [], []
    for c, r in res:
        t = total(r)
        if t > 0:
            names = sorted({f"{x.get('sggCd')} {x.get('umdNm')}" for x in r[3]})
            hit.append(c)
            desc.append(f"{c}={t}건({', '.join(names)})")
        elif not r[1].startswith("HTTP 200"):
            desc.append(f"{c}:{r[1]}")
    return hit, desc


for label, rng, old, months in (
    ("화성 4159x", range(41590, 41600), ["41590"], ("202601", "202501")),
    ("인천 281xx~282xx", range(28100, 28300), ["28110", "28140", "28260"], ("202605", "202501")),
):
    hit, desc = scan([str(c) for c in rng], "202610")
    print(f"  {label} 2026-10: " + (" · ".join(desc) or "없음"), flush=True)
    for ym in months:                       # 바뀌기 전 달은 어느 코드로 나오는가
        _, d2 = scan(sorted(set(hit) | set(old)), ym)
        print(f"  {label} {ym[:4]}-{ym[4:]} (찾은 코드와 옛 코드만): " + (" · ".join(d2) or "없음"), flush=True)

print("== 5. 전체 시군구 코드 2026-10 ==")
regions = json.loads((Path(__file__).resolve().parent / "regions.json").read_text(encoding="utf-8"))
t0 = time.monotonic()
with ThreadPoolExecutor(4) as ex:
    res = list(ex.map(lambda o: (o, call(o["lawd"], "202610", 1)), regions))
tot = [(o, total(r), r) for o, r in res]
print(f"  {len(regions)}개 코드 · {time.monotonic() - t0:.0f}초 · 거래 합계 {sum(max(t, 0) for _, t, _ in tot):,}건", flush=True)
print("  0건: " + (", ".join(f"{o['lawd']} {o['sido']} {o['name']}" for o, t, _ in tot if t == 0) or "없음"), flush=True)
bad = [(o, r) for o, t, r in tot if t < 0 or not r[1].startswith("HTTP 200") or r[2].get("resultCode") not in ("000", "00")]
print("  응답 이상: " + (", ".join(f"{o['lawd']}({r[1]} {r[2].get('resultCode')} {r[2].get('resultMsg') or r[2].get('returnAuthMsg')})" for o, r in bad[:20]) or "없음"), flush=True)
els = sorted(r[0] for _, _, r in tot)
print(f"  응답 시간: 중앙 {els[len(els) // 2]:.2f}초 · 최대 {els[-1]:.2f}초", flush=True)
