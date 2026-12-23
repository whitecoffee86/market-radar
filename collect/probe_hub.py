"""확인용 6: 카카오 주소 검색이 이 실행 환경에서 답하는지 — 걸린 시간과 결과 개수만 본다. 키와 주소는 출력하지 않는다."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

key = (os.environ.get("KAKAO_REST_KEY") or "").strip()
print("키 길이", len(key))
for q in ("경기도 양주시 덕계동 477-1", "경기도 양주시 덕계동", "서울특별시 강남구 대치동 316", "경기도 양주시 회정동"):
    t = time.time()
    try:
        req = urllib.request.Request("https://dapi.kakao.com/v2/local/search/address.json?" + urllib.parse.urlencode({"query": q, "size": 1}), headers={"Authorization": "KakaoAK " + key})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        docs = d.get("documents") or []
        print(q, "→", r.status, len(docs), "건", (docs[0].get("address_type"), docs[0].get("x"), docs[0].get("y")) if docs else "", f"{time.time() - t:.2f}초")
    except urllib.error.HTTPError as e:
        print(q, "→ HTTP", e.code, e.read()[:160].decode("utf-8", "replace"), f"{time.time() - t:.2f}초")
    except Exception as e:  # noqa: BLE001
        print(q, "→", type(e).__name__, str(e)[:120].replace(key, "***") if key else str(e)[:120], f"{time.time() - t:.2f}초")
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cy_geo
t = time.time()
try:
    print("cy_geo.ask →", cy_geo.ask(key, cy_geo.ADDR, "경기도 양주시 덕계동 477-1"), f"{time.time() - t:.2f}초")
except Exception as e:  # noqa: BLE001
    print("cy_geo.ask →", type(e).__name__, str(e)[:100], f"{time.time() - t:.2f}초")
