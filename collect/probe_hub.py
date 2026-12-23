"""확인용 4: 지금 쓰는 법정동 코드를 어디서 얻나(주민등록 인구 API·행정표준코드 전체 파일), 바뀐 시군구의 옛 코드·새 코드, 동별개요 세대 구분, 동시 호출. 키와 주소는 출력하지 않는다."""
import collections
import concurrent.futures as cf
import io
import json
import os
import time
import urllib.parse
import urllib.request
import zipfile

key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
if not key:
    raise SystemExit("DATA_GO_KR_KEY 없음")
BASE = "https://apis.data.go.kr/1613000/HsPmsHubService/"
POP = "https://apis.data.go.kr/1741000/stdgPpltnHhStus/selectStdgPpltnHhStus"
STAT = collections.Counter()


def get(url, q, tries=4):
    last = ""
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
                raw = r.read().decode("utf-8", "replace")
            STAT["ok"] += 1
            try:
                return json.loads(raw)
            except ValueError:
                return {"_raw": raw[:200].replace(key, "***")}
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__ + " " + str(getattr(e, "code", ""))
            STAT[last] += 1
            time.sleep(1 + 1.5 * k)
    return {"_fail": last}


def call(op, **q):
    d = get(BASE + op, {"serviceKey": key, "_type": "json", "numOfRows": "100", "pageNo": "1", **q})
    res = d.get("response") or d
    bod = res.get("body") or {}
    items = bod.get("items") or {}
    items = items.get("item") if isinstance(items, dict) else items
    if isinstance(items, dict):
        items = [items]
    return items or [], int(bod.get("totalCount") or 0), (res.get("header") or {}).get("resultCode") or d.get("_fail") or d.get("_raw")


def rows_of(d):
    for v in (d.values() if isinstance(d, dict) else []):
        if isinstance(v, list) and v and isinstance(v[0], dict):
            return v
        r = rows_of(v) if isinstance(v, dict) else None
        if r:
            return r
    return []


# ① 주민등록 인구 API 로 지금 코드 얻기
for stdg, lv, label in (("4159700000", 3, "화성 동탄구 읍면동"), ("4163000000", 3, "양주 읍면동"), ("4163000000", 4, "양주 lv4"), ("4136025300", 4, "남양주 진접읍 lv4"), ("4136025300", 3, "남양주 진접읍 lv3"), ("1221000000", 3, "광주 동구(통합 코드)")):
    d = get(POP, {"serviceKey": key, "stdgCd": stdg, "srchFrYm": "202610", "srchToYm": "202610", "lv": lv, "regSeCd": 1, "type": "JSON", "numOfRows": 100, "pageNo": 1})
    rows = rows_of(d)
    print(f"\n[인구] {label}: {len(rows)}줄 ·", (list(rows[0].keys()) if rows else json.dumps(d, ensure_ascii=False)[:300]))
    for x in rows[:4] + rows[-2:]:
        print("   ", {k: v for k, v in x.items() if any(t in k.lower() for t in ("cd", "nm"))})

# ② 행정표준코드 전체 파일
for method, data in (("POST", b"codeseId=%EB%B2%95%EC%A0%95%EB%8F%99%EC%BD%94%EB%93%9C"), ("GET", None)):
    try:
        u = "https://www.code.go.kr/etc/codeFullDown.do" + ("" if data else "?codeseId=%EB%B2%95%EC%A0%95%EB%8F%99%EC%BD%94%EB%93%9C")
        with urllib.request.urlopen(urllib.request.Request(u, data=data, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.code.go.kr/stdcode/regCodeL.do"}), timeout=60) as r:
            b = r.read()
        print(f"\n[code.go.kr {method}] {len(b)}바이트 · {r.headers.get('Content-Type')} · {r.headers.get('Content-Disposition')}")
        if b[:2] == b"PK":
            z = zipfile.ZipFile(io.BytesIO(b))
            for n in z.namelist():
                t = z.read(n).decode("cp949", "replace").splitlines()
                live = [x for x in t[1:] if x.rstrip().endswith("존재")]
                print("   ", n.encode("cp437", "replace").decode("cp949", "replace"), len(t), "줄 · 존재", len(live), "·", t[:2], "·", [x for x in live if x.startswith(("41597", "12", "28125"))][:6])
            break
        print("   ", b[:200])
    except Exception as e:  # noqa: BLE001
        print(f"\n[code.go.kr {method}] 실패 {type(e).__name__} {getattr(e, 'code', '')}")

# ③ 바뀐 시군구: 옛 코드와 새 코드
for g, b, label in (("41590", "12900", "화성 오산동 옛 코드"), ("41597", "12900", "화성 동탄구 12900"), ("41597", "10100", "화성 동탄구 10100"), ("41597", "10200", "화성 동탄구 10200"), ("29170", "12000", "광주 북구 옛"), ("46110", "10100", "목포 옛"), ("12110", "10100", "목포 새"), ("42110", "10100", "춘천 옛"), ("51110", "10100", "춘천 새"), ("45111", "10100", "전주 완산 옛"), ("52111", "10100", "전주 완산 새")):
    it, total, code = call("getHpBasisOulnInfo", sigunguCd=g, bjdongCd=b)
    cr = sorted(str(r.get("crtnDay") or "") for r in it)
    print(f"[옛/새] {label} {g}-{b}: 전체 {total} · {code} · 생성일 {cr[0] if cr else ''}~{cr[-1] if cr else ''} · {(it[0].get('platPlc') if it else '')}")

# ④ 동별개요 세대 구분(관리번호를 문자로 맞춰서)
for g, b, bun, ji, pg in (("41630", "11600", "0152", "0000", "0"), ("41630", "11700", "0000", "0000", "2")):
    base, _, _ = call("getHpBasisOulnInfo", sigunguCd=g, bjdongCd=b)
    names = {str(r.get("mgmHsrgstPk")): (r.get("bldNm"), r.get("totHhldCnt"), r.get("block")) for r in base}
    d, total, code = call("getHpDongOulnInfo", sigunguCd=g, bjdongCd=b, platGbCd=pg, bun=bun, ji=ji)
    print(f"\n[동별개요] {g}-{b} {bun}-{ji}: {len(d)}/{total} · {code}")
    if d:
        print("   칸:", sorted(d[0].keys()))
        print("   줄 예:", json.dumps({k: v for k, v in d[0].items() if v not in (None, "", " ", 0)}, ensure_ascii=False)[:700])
    by = collections.defaultdict(list)
    for x in d:
        by[str(x.get("mgmHsrgstPk"))].append(x)
    for pk, v in by.items():
        hk = sorted({k for x in v for k in x if "hhld" in k.lower()})
        print("   ", names.get(pk), len(v), "동 ·", {k: sum(int(float(x.get(k) or 0)) for x in v) for k in hk if sum(int(float(x.get(k) or 0)) for x in v)}, "· 용도", collections.Counter(str(x.get("mainPurpsCdNm") or x.get("purpsCdNm")) for x in v).most_common(3))
# 블록 이름으로 좁혀지는지
d, total, code = call("getHpDongOulnInfo", sigunguCd="41630", bjdongCd="11700", platGbCd="2", bun="0000", ji="0000", block="양주회천지구 A7블록")
print("[동별개요] block 칸으로 좁히기:", total, code)

# ⑤ 동시 호출
codes = ["11680-10300", "41630-11400", "41630-11600", "41630-11700", "41590-12900", "41465-10500", "41220-12800", "41360-25300"] * 6
for workers in (4, 8, 16):
    STAT.clear()
    t = time.time()
    with cf.ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(lambda c: call("getHpBasisOulnInfo", sigunguCd=c[:5], bjdongCd=c[6:], numOfRows="100")[2], codes))
    print(f"\n[동시 {workers}] {len(codes)}번 {time.time() - t:.1f}초 · 결과 {collections.Counter(res).most_common(4)} · 통신 {dict(STAT)}")
