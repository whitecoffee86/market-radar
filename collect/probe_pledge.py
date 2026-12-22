"""권익위 민원 분석(minAnalsInfoView8) 한 번만 불러 보기 — 같은 키로 연달아 부르면 5분 막히므로 딱 1회."""
import json
import os
import urllib.parse
import urllib.request

KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()
U = "https://apis.data.go.kr/1140100/minAnalsInfoView8/minPrcsInstInfo"
q = {"serviceKey": urllib.parse.unquote(KEY), "target": "pttn", "searchword": "소음", "dateFrom": "20250101", "dateTo": "20251231",
     "mainSubCode": "6410000", "resultType": "json"}
try:
    r = urllib.request.urlopen(urllib.request.Request(U + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "market-radar"}), timeout=40)
    st, b = r.status, r.read().decode("utf-8", "replace")
except urllib.error.HTTPError as e:
    st, b = e.code, e.read().decode("utf-8", "replace")
print("HTTP", st, len(b), "자")
print(b[:2500])
