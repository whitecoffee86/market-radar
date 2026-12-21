"""K-apt(공동주택관리정보시스템) 두 API가 키를 받는지, 어떤 이름·열로 오는지 한 번씩만 불러 본다. 키는 출력하지 않는다."""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trades as T  # noqa: E402

key = T.get_key()
if not key:
    sys.exit("DATA_GO_KR_KEY 없음")


def get(url, **q):
    q = {"serviceKey": key, "_type": "json", **q}
    try:
        with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(q), timeout=60) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except Exception as e:  # noqa: BLE001
        return 0, f"{type(e).__name__} {str(e)[:200]}"


def show(tag, st, body):
    body = body.replace(key, "***")
    print(f"[{tag}] HTTP {st} · {len(body):,}자 · {body[:420]}")


first = None
for svc in ("AptListService4", "AptListService3"):
    for op in ("getSigunguAptList", "getTotalAptList", "getLegaldongAptList"):
        nm = op + svc[-1]
        q = {"sigunguCode": "11650", "pageNo": 1, "numOfRows": 3} if "Sigungu" in op else {"bjdCode": "1165010800", "pageNo": 1, "numOfRows": 3} if "Legaldong" in op else {"pageNo": 1, "numOfRows": 3}
        st, b = get(f"https://apis.data.go.kr/1613000/{svc}/{nm}", **q)
        show(f"목록 {svc}/{nm}", st, b)
        if st == 200 and b.lstrip().startswith("{") and first is None:
            try:
                j = json.loads(b)
                items = j.get("response", {}).get("body", {}).get("items") or j.get("body", {}).get("items") or []
                if isinstance(items, dict):
                    items = items.get("item") or []
                if isinstance(items, dict):
                    items = [items]
                if items:
                    first = items[0]
                    print("   열:", ", ".join(items[0].keys()), "| totalCount", j.get("response", {}).get("body", {}).get("totalCount") or j.get("body", {}).get("totalCount"))
            except ValueError:
                pass
code = (first or {}).get("kaptCode") or "A10027875"
for svc in ("AptBasisInfoServiceV6",):
    for op in ("getAphusBassInfo", "getAphusDtlInfo"):
        nm = op + svc[-2:]
        st, b = get(f"https://apis.data.go.kr/1613000/{svc}/{nm}", kaptCode=code)
        show(f"기본 {svc}/{nm} {code}", st, b[:200])
        try:
            it = json.loads(b)["response"]["body"]["item"]
            print("   항목:", " | ".join(f"{k}={str(v)[:24]}" for k, v in it.items()))
        except Exception as e:
            print("   (해석 못 함)", type(e).__name__)
