#!/usr/bin/env python3
"""주소→좌표 서비스들이 GitHub 실행 환경(해외 서버)에서 닿는지 확인한다. 키 없이 부르므로 '인증 오류'가 오면 닿는 것이다."""
import time
import urllib.error
import urllib.request

for name, url in (
    ("브이월드 지오코더", "https://api.vworld.kr/req/address?service=address&request=getCoord&version=2.0&type=road&address=x&key=x"),
    ("카카오 로컬", "https://dapi.kakao.com/v2/local/search/address.json?query=x"),
    ("도로명주소 좌표제공", "https://business.juso.go.kr/addrlink/addrCoordApi.do?confmKey=x&admCd=1&rnMgtSn=1&udrtYn=0&buldMnnm=1&buldSlno=0&resultType=json"),
    ("도로명주소 검색", "https://business.juso.go.kr/addrlink/addrLinkApi.do?confmKey=x&keyword=x&resultType=json"),
    ("네이버 클라우드 지오코딩", "https://maps.apigw.ntruss.com/map-geocode/v2/geocode?query=x"),
):
    for attempt in range(3):
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "market-radar"}), timeout=15) as r:
                out = f"HTTP {r.status} · {r.read(160).decode('utf-8', 'replace')!r}"
        except urllib.error.HTTPError as e:
            out = f"HTTP {e.code} · {e.read(160).decode('utf-8', 'replace')!r}"
        except Exception as e:  # noqa: BLE001
            out = f"연결 실패 {type(e).__name__}"
        print(f"[{name}] {attempt + 1}번째 · {time.monotonic() - t0:.1f}초 · {out}", flush=True)
        time.sleep(1)
