"""한국은행 ECOS(sample 키)와 네이버 검색 API가 깃허브 서버에서 열리는지 확인."""
import json, time, urllib.request, urllib.error
def hit(name, url, headers=None):
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=headers or {"User-Agent": "Mozilla/5.0"}), timeout=30)
        b = r.read().decode("utf-8", "replace")
        print(name, r.status, round(time.time() - t, 1), "s |", b[:600].replace("\n", " "))
    except urllib.error.HTTPError as e:
        print(name, "HTTP", e.code, round(time.time() - t, 1), "s |", e.read().decode("utf-8", "replace")[:300])
    except Exception as e:
        print(name, "실패", type(e).__name__, str(e)[:200], round(time.time() - t, 1), "s")
B = "https://ecos.bok.or.kr/api/"
hit("ECOS 기준금리", B + "StatisticSearch/sample/json/kr/1/5/722Y001/M/202601/202611/0101000")
hit("ECOS 통계표 목록", B + "StatisticTableList/sample/json/kr/1/5/")
hit("ECOS 대출금리 검색", B + "StatisticItemList/sample/json/kr/1/10/121Y006")
hit("네이버 검색(키 없음)", "https://openapi.naver.com/v1/search/news.json?query=%EB%B6%80%EB%8F%99%EC%82%B0&display=1")
