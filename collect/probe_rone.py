"""정책브리핑·국토부 RSS 주소 다시 찾기."""
import re, time, urllib.request, urllib.error
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
def get(u, to=40):
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=to)
        return r.status, r.geturl(), r.read().decode("utf-8", "replace"), round(time.time() - t, 1)
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Location"), "", round(time.time() - t, 1)
    except Exception as e:
        return type(e).__name__, "", "", round(time.time() - t, 1)
s, f, b, t = get("https://www.korea.kr/etc/rss.do")
hs = sorted(set(re.findall(r'href="([^"]*\.xml[^"]*)"', b)))
print("정책브리핑 xml 링크", len(hs)); [print("  ", h) for h in hs if any(k in h for k in ("molit", "moef", "fsc", "press", "policy", "dept", "brief"))][:60]
print([h for h in hs][:15])
for u in ("http://www.molit.go.kr/USR/p_etc_rsssvc/m_123/ers.jsp", "https://www.molit.go.kr/USR/p_etc_rsssvc/m_123/ers.jsp"):
    s, f, b, t = get(u); print("국토부", u[:10], s, f, t, len(b))
    for m in sorted(set(re.findall(r'(?:href|value)="([^"]*(?:rss|RSS)[^"]*)"', b)))[:30]: print("    ", m)
for u in ("https://www.korea.kr/rss/dept_molit.xml",):
    for i in range(2):
        s, f, b, t = get(u, 60); print(u, s, t, len(b), b[:200].replace("\n", " "))
