"""확인용 5: 지금 호출이 되는지(하루 한도) — 한 번만 불러 응답 머리만 본다. 키와 주소는 출력하지 않는다."""
import os
import urllib.error
import urllib.parse
import urllib.request

key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
for op in ("getHpBasisOulnInfo", "getHpDongOulnInfo"):
    q = {"serviceKey": key, "_type": "json", "numOfRows": "1", "pageNo": "1", "sigunguCd": "41630", "bjdongCd": "11700", "platGbCd": "0", "bun": "0930", "ji": "0000"}
    try:
        with urllib.request.urlopen(urllib.request.Request("https://apis.data.go.kr/1613000/HsPmsHubService/" + op + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
            raw = r.read().decode("utf-8", "replace")
            print(op, r.status, {k: v for k, v in r.headers.items() if "limit" in k.lower() or "remain" in k.lower() or "retry" in k.lower()}, raw[:300].replace(key, "***"))
    except urllib.error.HTTPError as e:
        print(op, "HTTP", e.code, {k: v for k, v in e.headers.items() if "limit" in k.lower() or "remain" in k.lower() or "retry" in k.lower()}, e.read()[:300].decode("utf-8", "replace").replace(key, "***"))
    except Exception as e:  # noqa: BLE001
        print(op, type(e).__name__)
