#!/usr/bin/env python3
"""청약홈 API가 어떻게 답하는지 짧게 확인한다(값은 찍지 않고 건수·항목 이름·걸린 시간만).

실행: Actions → 매일 수집 → Run workflow 에서 probe 를 켠다.  키와 주소는 출력하지 않는다.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.odcloud.kr/api"
D = BASE + "/ApplyhomeInfoDetailSvc/v1/"
C = BASE + "/ApplyhomeInfoCmpetRtSvc/v1/"
key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
if "%" in key:
    key = urllib.parse.unquote(key)
if not key:
    print("키가 없습니다.")
    sys.exit(0)

CASES = [
    ("분양정보 1건", D + "getAPTLttotPblancDetail", {"perPage": 1}),
    ("분양정보 날짜 조건 1건", D + "getAPTLttotPblancDetail", {"perPage": 1, "cond[RCRIT_PBLANC_DE::GTE]": "2024-01-01"}),
    ("분양정보 날짜 조건 100건", D + "getAPTLttotPblancDetail", {"perPage": 100, "cond[RCRIT_PBLANC_DE::GTE]": "2024-01-01"}),
    ("분양정보 날짜 조건 1000건", D + "getAPTLttotPblancDetail", {"perPage": 1000, "cond[RCRIT_PBLANC_DE::GTE]": "2024-01-01"}),
    ("분양정보 1000건 둘째 쪽", D + "getAPTLttotPblancDetail", {"perPage": 1000, "page": 2, "cond[RCRIT_PBLANC_DE::GTE]": "2024-01-01"}),
    ("분양정보 끝을 넘긴 쪽", D + "getAPTLttotPblancDetail", {"perPage": 1000, "page": 50, "cond[RCRIT_PBLANC_DE::GTE]": "2024-01-01"}),
    ("주택형 1건", D + "getAPTLttotPblancMdl", {"perPage": 1}),
    ("경쟁률 1건", C + "getAPTLttotPblancCmpet", {"perPage": 1}),
    ("경쟁률 1000건", C + "getAPTLttotPblancCmpet", {"perPage": 1000}),
    ("가점 1건", C + "getAptLttotPblancScore", {"perPage": 1}),
    ("특별공급 1건", C + "getAPTSpsplyReqstStus", {"perPage": 1}),
    ("무순위 1건", D + "getRemndrLttotPblancDetail", {"perPage": 1, "cond[RCRIT_PBLANC_DE::GTE]": "2024-01-01"}),
    ("임의공급 1건", D + "getOPTLttotPblancDetail", {"perPage": 1, "cond[RCRIT_PBLANC_DE::GTE]": "20240101"}),
]
for name, url, extra in CASES:
    params = {"page": 1, "perPage": 10, "returnType": "JSON", "serviceKey": key}
    params.update(extra)
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            buf = bytearray()
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                buf += chunk
                if time.monotonic() - t0 > 120:
                    raise TimeoutError("120초를 넘김")
        body = json.loads(buf.decode("utf-8"))
        data = body.get("data") or []
        meta = {k: v for k, v in body.items() if k != "data"}
        print(f"[{name}] {time.monotonic() - t0:.1f}초 · {len(buf):,}바이트 · {meta} · data {len(data)}행", flush=True)
        if data and extra.get("perPage") == 1:
            print("    항목: " + ", ".join(sorted(data[0].keys())), flush=True)
        if data and "RCRIT_PBLANC_DE" in data[0]:
            ds = sorted(str(x.get("RCRIT_PBLANC_DE")) for x in data)
            print(f"    모집공고일 범위: {ds[0]} ~ {ds[-1]}", flush=True)
    except urllib.error.HTTPError as e:
        msg = e.read(300).decode("utf-8", "replace").replace(key, "***")
        print(f"[{name}] HTTP {e.code} · {time.monotonic() - t0:.1f}초 · {msg}", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"[{name}] 실패 {type(e).__name__} · {time.monotonic() - t0:.1f}초", flush=True)
