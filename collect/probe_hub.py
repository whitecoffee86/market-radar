"""확인용 3: 한 번에 받을 수 있는 줄 수, 호출 속도, 대기 단지의 동별개요(분양·임대 세대 구분)와 연결 고리. 키와 주소는 출력하지 않는다."""
import collections
import json
import os
import time
import urllib.parse
import urllib.request

key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
if not key:
    raise SystemExit("DATA_GO_KR_KEY 없음")
BASE = "https://apis.data.go.kr/1613000/HsPmsHubService/"


def call(op, **q):
    q = {"serviceKey": key, "_type": "json", "numOfRows": "100", "pageNo": "1", **q}
    last = ""
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(BASE + op + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
                raw = r.read().decode("utf-8", "replace")
            try:
                d = json.loads(raw)
            except ValueError:
                return None, 0, "JSON 아님: " + raw[:160].replace(key, "***")
            res = d.get("response") or d
            bod = res.get("body") or {}
            items = bod.get("items") or {}
            items = items.get("item") if isinstance(items, dict) else items
            if isinstance(items, dict):
                items = [items]
            return items or [], int(bod.get("totalCount") or 0), (res.get("header") or {}).get("resultCode")
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__ + " " + str(getattr(e, "code", ""))
            time.sleep(1.5 + 2 * k)
    return None, 0, "실패 " + last


# ① 한 번에 몇 줄까지
for n in ("100", "500", "1000", "3000"):
    t = time.time()
    items, total, code = call("getHpBasisOulnInfo", sigunguCd="41465", bjdongCd="10100", numOfRows=n)
    print(f"numOfRows={n}: 받은 줄 {None if items is None else len(items)} / 전체 {total} · {code} · {time.time() - t:.2f}초")
# ② 속도: 줄이 없는 동 20번
t = time.time()
for i in range(20):
    call("getHpBasisOulnInfo", sigunguCd="41630", bjdongCd="11700", numOfRows="10")
print(f"호출 20번 {time.time() - t:.1f}초")

# ③ 대기 단지의 동별개요
rows = []
for b in ("11400", "11600", "11700"):
    it, total, _ = call("getHpBasisOulnInfo", sigunguCd="41630", bjdongCd=b, numOfRows="1000")
    rows += it or []
cand = [r for r in rows if int(r.get("totHhldCnt") or 0) >= 300 and str(r.get("apprvDay") or "") >= "20220101"]
print("양주 3개 동 2022년 이후 승인 300세대 이상:", len(cand))
print("기본개요 줄 예:", json.dumps(cand[0], ensure_ascii=False))
for r in cand[:9]:
    q = dict(sigunguCd=r["sigunguCd"], bjdongCd=r["bjdongCd"], platGbCd=str(r.get("platGbCd") or "0"), bun=str(r.get("bun") or ""), ji=str(r.get("ji") or ""), numOfRows="300")
    d, total, code = call("getHpDongOulnInfo", **q)
    d = d or []
    same = [x for x in d if x.get("mgmHsrgstPk") == r.get("mgmHsrgstPk")]
    hk = sorted({k for x in d for k in x if "hhld" in k.lower() or "Hhld" in k})
    sums = {k: sum(int(float(x.get(k) or 0)) for x in same) for k in hk}
    print(f"\n■ {r.get('bldNm')} · {r.get('platPlc')} [{r.get('splotNm') or ''} {r.get('block') or ''}] 세대 {r.get('totHhldCnt')} 승인 {r.get('apprvDay')} 착공예정 {r.get('stcnsSchedDay')} 착공 {r.get('stcnsDay')} 사용검사예정 {r.get('useInsptSchedDay')}")
    print(f"   동별개요 {len(d)}/{total}줄 · 같은 관리번호 {len(same)}줄 · 세대 합(같은 관리번호) {({k: v for k, v in sums.items() if v})}")
    if d and not same:
        print("   관리번호 예:", r.get("mgmHsrgstPk"), "↔", collections.Counter(x.get("mgmHsrgstPk") for x in d).most_common(3), "· 이름", collections.Counter(str(x.get("bldNm")) for x in d).most_common(3))
    if same:
        print("   동별개요 줄 예:", json.dumps({k: v for k, v in same[0].items() if v not in (None, "", " ", 0)}, ensure_ascii=False)[:900])
# ④ 다른 기능의 칸
r = cand[0]
for op in ("getHpPlatPlcInfo", "getHpJijiguInfo", "getHpFlrOulnInfo", "getHpHoOulnInfo", "getHpAtchJibunInfo", "getHpSubFcltInfo", "getHpHsrgstInfo"):
    d, total, code = call(op, sigunguCd=r["sigunguCd"], bjdongCd=r["bjdongCd"], numOfRows="3")
    print(f"\n{op}: {code} 전체 {total} ·", (json.dumps(d[0], ensure_ascii=False)[:500] if d else d))
