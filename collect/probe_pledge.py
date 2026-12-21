"""선관위 당선인 정보 + 선거공약 정보가 DATA_GO_KR_KEY로 불러지는지 확인(키는 찍지 않는다)."""
import json
import os
import urllib.parse
import urllib.request

KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()


def get(url, **q):
    q = {"serviceKey": urllib.parse.unquote(KEY), **q}
    u = url + "?" + urllib.parse.urlencode(q)
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "market-radar"}), timeout=30)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, type(e).__name__


W = "https://apis.data.go.kr/9760000/WinnerInfoInqireService2/getWinnerInfoInqire"
P = "https://apis.data.go.kr/9760000/ElecPrmsInfoInqireService/getCnddtElecPrmsInfoInqire"
for tc, sd in (("4", "경기도"), ("3", ""), ("11", "")):
    q = {"sgId": "20260603", "sgTypecode": tc, "numOfRows": "3", "pageNo": "1", "resultType": "json"}
    if sd:
        q["sdName"] = sd
    st, b = get(W, **q)
    print(f"[당선인 종류{tc} {sd}] HTTP {st} · {b[:300].replace(chr(10), ' ')}")
    try:
        j = json.loads(b)["response"]["body"]
        items = j["items"]["item"]
        items = items if isinstance(items, list) else [items]
        print("    전체", j.get("totalCount"), "| 항목:", ", ".join(items[0].keys()))
        for it in items[:3]:
            print("   ", it.get("huboid"), it.get("sdName"), it.get("wiwName"), it.get("sggName"), it.get("name"), it.get("jdName"))
        h = items[0].get("huboid")
        st2, b2 = get(P, sgId="20260603", sgTypecode=tc, cnddtId=h, numOfRows="1", pageNo="1", resultType="json")
        it = json.loads(b2)["response"]["body"]["items"]["item"]
        it = it[0] if isinstance(it, list) else it
        print(f"    공약 HTTP {st2} · 공약 수 {it.get('prmsCnt')}")
        for i in range(1, 11):
            if it.get(f"prmsTitle{i}"):
                print("     ", it.get(f"prmsOrd{i}"), "|", it.get(f"prmsRealmName{i}"), "|", it.get(f"prmsTitle{i}")[:70], "|", (it.get(f"prmsCont{i}") or "")[:80].replace("\n", " "))
    except Exception as e:
        print("    (해석 못 함)", type(e).__name__, e)
