"""확인용: 건축HUB 주택인허가정보(주택건설사업계획승인) — 어떤 주소로 무엇을 넣어야 하고 무엇이 나오는지 본다. 키와 주소는 출력하지 않는다."""
import json
import os
import urllib.parse
import urllib.request

key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
if not key:
    raise SystemExit("DATA_GO_KR_KEY 없음")
BASE = "https://apis.data.go.kr/1613000/HsPmsHubService/"


def call(op, **q):
    q = {"serviceKey": key, "_type": "json", "numOfRows": "5", "pageNo": "1", **q}
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + op + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
            body = r.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        code = getattr(e, "code", "")
        try:
            extra = e.read().decode("utf-8", "replace")[:200].replace(key, "***")
        except Exception:  # noqa: BLE001
            extra = ""
        return None, f"실패 {type(e).__name__} {code} {extra}"
    try:
        d = json.loads(body)
    except ValueError:
        return None, "JSON 아님: " + body[:240].replace(key, "***")
    res = d.get("response") or d
    head, bod = res.get("header") or {}, res.get("body") or {}
    items = (bod.get("items") or {})
    items = items.get("item") if isinstance(items, dict) else items
    if isinstance(items, dict):
        items = [items]
    return items or [], f"{head.get('resultCode')} {head.get('resultMsg')} · 전체 {bod.get('totalCount')}"


def show(label, op, **q):
    items, msg = call(op, **q)
    shown = {k: v for k, v in q.items()}
    print(f"[{label}] {op} {shown} → {msg}" + (f" · 받은 {len(items)}줄" if items is not None else ""))
    return items


G, B = "11680", "10300"            # 서울 강남구 개포동
print("① 오퍼레이션 이름 찾기")
ok = None
for op in ("getHpBasisOulnInfo", "getHsBasisOulnInfo", "getHpBasisOuln", "getBasisOulnInfo"):
    it = show("이름", op, sigunguCd=G, bjdongCd=B)
    if it is not None and ok is None and it:
        ok = op
ok = ok or "getHpBasisOulnInfo"
print("\n② 응답 항목 (", ok, ")")
it = show("개포동", ok, sigunguCd=G, bjdongCd=B, numOfRows="100") or []
if it:
    print("  항목 이름:", sorted(it[0].keys()))
    for x in it[:6]:
        print("  ", json.dumps({k: v for k, v in x.items() if v not in (None, "", " ")}, ensure_ascii=False)[:1100])
    import collections
    for k in sorted(it[0].keys()):
        vals = [str(x.get(k)) for x in it if x.get(k) not in (None, "", " ")]
        if vals and any(w in k.lower() for w in ("day", "date", "ymd", "gb", "cd", "stts", "kind", "nm", "cnt")):
            print(f"    {k}: 값 있는 줄 {len(vals)}/{len(it)} · 예 {collections.Counter(vals).most_common(4)}")
print("\n③ 법정동을 빼거나 비워도 되는가")
show("법정동 없음", ok, sigunguCd=G)
show("법정동 빈칸", ok, sigunguCd=G, bjdongCd="")
show("법정동 00000", ok, sigunguCd=G, bjdongCd="00000")
print("\n④ 날짜 조건")
show("2024~", ok, sigunguCd=G, bjdongCd=B, startDate="20240101", endDate="20261231", numOfRows="100")
show("2026", ok, sigunguCd=G, bjdongCd=B, startDate="20260101", endDate="20261231", numOfRows="100")
print("\n⑤ 다른 곳 (양주시 41630 옥정동·덕계동 추정 코드, 화성시 41590)")
for g, b in (("41630", "11300"), ("41630", "10900"), ("41630", "25021"), ("41590", "12600"), ("41590", "13400")):
    x = show("다른 곳", ok, sigunguCd=g, bjdongCd=b, numOfRows="3")
    if x:
        print("     ", json.dumps({k: v for k, v in x[0].items() if v not in (None, "", " ")}, ensure_ascii=False)[:500])
print("\n⑥ 대지위치·동별개요 오퍼레이션")
for op in ("getHpPlatPlcInfo", "getHpDongOulnInfo", "getHpJijiguInfo", "getHpAtchJibunInfo"):
    x = show("기타", op, sigunguCd=G, bjdongCd=B, numOfRows="2")
    if x:
        print("     ", sorted(x[0].keys()))
