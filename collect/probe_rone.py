"""뉴스 피드 후보가 깃허브 서버에서 열리는지, RSS 주소 목록 찾기."""
import re, time, urllib.request, urllib.parse, urllib.error
UA = {"User-Agent": "Mozilla/5.0 (compatible; market-radar/1.0)"}
def get(u):
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30)
        b = r.read().decode("utf-8", "replace")
        return r.status, b, round(time.time() - t, 1)
    except urllib.error.HTTPError as e:
        return e.code, "", round(time.time() - t, 1)
    except Exception as e:
        return type(e).__name__, "", round(time.time() - t, 1)
s, b, t = get("https://www.molit.go.kr/USR/p_etc_rsssvc/m_123/ers.jsp")
print("국토부 RSS 안내", s, t, len(b))
for m in sorted(set(re.findall(r'(https?://[^"\'<> ]*(?:rss|RSS)[^"\'<> ]*)', b)))[:40]: print("  ", m)
for a, h in re.findall(r'<td[^>]*>\s*([^<]{2,30})\s*</td>\s*<td[^>]*>\s*<a[^>]+href="([^"]+)"', b)[:40]: print("  ", a.strip(), h)
s, b, t = get("https://www.korea.kr/etc/rss.do")
print("정책브리핑 RSS 안내", s, t, len(b))
for m in sorted(set(re.findall(r'(https?://www\.korea\.kr/rss/[^"\'<> ]+)', b)))[:80]: print("  ", m)
for u in ("https://www.korea.kr/rss/dept_molit.xml", "https://www.korea.kr/rss/pressrelease.xml", "https://www.korea.kr/rss/policy.xml",
          "https://news.google.com/rss/search?q=" + urllib.parse.quote("아파트 분양 when:7d") + "&hl=ko&gl=KR&ceid=KR:ko"):
    s, b, t = get(u)
    items = re.findall(r"<item>.*?<title>(.*?)</title>.*?<pubDate>(.*?)</pubDate>", b, re.S)
    print(u[:90], s, t, "items", len(items))
    for x in items[:3]: print("    ", x[0][:90].replace("<![CDATA[", "").replace("]]>", ""), "|", x[1])
