"""정책 쪽 시험: 정책브리핑 목록 읽기(policy_feed.py)와 손으로 고치는 policy.json 의 모양 점검.

예약 작업이나 사람이 policy.json 을 고친 뒤 이 시험이 통과해야 올린다.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import policy_feed as pf  # noqa: E402

fails = []


def check(ok, msg):
    if not ok:
        fails.append(msg)


# 1) 목록 읽기: 강조 표시가 섞인 제목, 날짜 뒤 부처, 첨부 안내 문구 지우기
PAGE = """
<ul class="list">
<li><a href="/briefing/pressReleaseView.do?newsId=156794486&pageIndex=1&srchWord=주택">
  <span class="text"><strong>[참고] 수도권 내 규제지역 유지 및 토지거래허가구역 6개월 연장</strong>
  <span class="lead">[참고] 수도권 내 규제지역 유지 및 토지거래허가구역 6개월 연장 관련 보도자료 내용입니다. 자세한 내용은 첨부파일을 참고하시기 바랍니다.</span></span>
  <span class="source"><span>2026-12-18</span><span>국토교통부</span></span></a></li>
<li><a href="/briefing/pressReleaseView.do?newsId=156794246&pageIndex=1">
  <span class="text"><strong>전입세대정보 온라인 제공, 지방은행까지 확대... <em>주택</em>담보대출 서류 부담 줄인다.</strong>
  <span class="lead">전입세대정보는 해당 건물에 주민등록이 되어 있는 세대주와 동거인의 정보로</span></span>
  <span class="source"><span>2026-12-17</span><span>행정안전부</span></span></a></li>
<li><a href="/briefing/pressReleaseView.do?newsId=156794191&pageIndex=1">
  <span class="text"><strong>조달청 용역분야 입찰동향</strong><span class="lead">한국토지<em>주택</em>공사 수요</span></span>
  <span class="source"><span>2026-12-17</span><span>조달청</span></span></a></li>
<li><a href="/briefing/pressReleaseView.do?newsId=156793785&pageIndex=1">
  <span class="text"><strong>'27년 표준지·표준<em>주택</em> 공시가격(안), 16일부터 열람</strong></span>
  <span class="source"><span>2026-12-15</span><span>국토교통부</span></span></a></li>
<li><a href="/briefing/pressReleaseView.do?newsId=156700001&pageIndex=1">
  <span class="text"><strong>[장관동정] 겨울철 제설대책 이행 철저</strong></span>
  <span class="source"><span>2026-12-14</span><span>국토교통부</span></span></a></li>
</ul>"""
rows = pf.parse(PAGE)
check(len(rows) == 5, "목록 5건을 읽어야 함: %d" % len(rows))
r0 = rows[0] if rows else {}
check(r0.get("t") == "[참고] 수도권 내 규제지역 유지 및 토지거래허가구역 6개월 연장", "제목: %r" % r0.get("t"))
check(r0.get("o") == "국토교통부" and r0.get("d") == "2026-12-18", "부처·날짜: %r" % r0)
check("첨부파일" not in r0.get("l", "x"), "첨부 안내 문구를 지워야 함: %r" % r0.get("l"))
check(rows[1]["t"].endswith("주택담보대출 서류 부담 줄인다.") if len(rows) > 1 else False, "강조 표시는 붙여 써야 함: %r" % (rows[1]["t"] if len(rows) > 1 else ""))
kept = [pf.tag(r) for r in rows if pf.keep(r)]
ids = [r["id"] for r in kept]
check(ids == ["156794486", "156794246", "156793785"], "남길 것: 규제·대출·공시가격, 뺄 것: 조달청·장관동정 → %r" % ids)
by = {r["id"]: r for r in kept}
check(by.get("156794486", {}).get("c", [None])[0] == "규제" and by["156794486"].get("k") == 1, "토허 연장은 규제·굵직한 발표: %r" % by.get("156794486"))
check("대출" in by.get("156794246", {}).get("c", []), "주택담보대출은 대출: %r" % by.get("156794246"))
check("세제" in by.get("156793785", {}).get("c", []), "공시가격은 세제: %r" % by.get("156793785"))
check(by.get("156794486", {}).get("u", "").startswith("https://www.korea.kr/briefing/pressReleaseView.do?newsId="), "원문 링크")

# 2) 전체 흐름: 받아 둔 HTML 로 돌려 파일 모양 확인, 지난 파일과 합치기
tmp = tempfile.mkdtemp()
try:
    hd = os.path.join(tmp, "html")
    os.makedirs(hd)
    open(os.path.join(hd, "주택_1.html"), "w", encoding="utf-8").write(PAGE)
    dd = os.path.join(tmp, "data")
    os.makedirs(dd)
    json.dump({"items": [{"id": "1", "d": "2026-12-10", "o": "금융위원회", "t": "지난 발표", "l": "", "u": "x", "c": ["대출"]},
                         {"id": "2", "d": "2026-09-01", "o": "금융위원회", "t": "너무 오래된 발표", "l": "", "u": "x", "c": ["대출"]}]},
              open(os.path.join(dd, "policy_feed.json"), "w", encoding="utf-8"))
    gd = os.path.join(tmp, "g")
    os.makedirs(gd)
    open(os.path.join(gd, "g0.xml"), "w", encoding="utf-8").write("""<rss><channel>
<item><title>[참고] 수도권 내 규제지역 유지 및 토지거래허가구역 6개월 연장 - 대한민국 정책브리핑</title><link>https://news.google.com/rss/articles/AAA</link>
<pubDate>Fri, 18 Dec 2026 06:00:00 GMT</pubDate><source url="https://www.korea.kr">대한민국 정책브리핑</source></item>
<item><title>2027년 주택 공급계획 발표 - 대한민국 정책브리핑</title><link>https://news.google.com/rss/articles/BBB</link>
<pubDate>Thu, 17 Dec 2026 01:00:00 GMT</pubDate><source url="https://www.korea.kr">대한민국 정책브리핑</source></item>
<item><title>수도권 규제지역 유지·토지거래허가구역 6개월 연장 - 대한민국 정책브리핑</title><link>https://news.google.com/rss/articles/DDD</link>
<pubDate>Fri, 18 Dec 2026 07:00:00 GMT</pubDate><source url="https://www.korea.kr">대한민국 정책브리핑</source></item>
<item><title>집값만 준비하면 끝? 첫 내 집 마련 전 챙겨야 할 취득세 - 영상 | 멀티미디어 - 대한민국 정책브리핑</title><link>https://news.google.com/rss/articles/EEE</link>
<pubDate>Fri, 18 Dec 2026 07:00:00 GMT</pubDate><source url="https://www.korea.kr">대한민국 정책브리핑</source></item>
<item><title>다른 언론 기사 - 한국경제</title><link>https://news.google.com/rss/articles/CCC</link>
<pubDate>Thu, 17 Dec 2026 01:00:00 GMT</pubDate><source url="https://www.hankyung.com">한국경제</source></item>
</channel></rss>""")
    env = dict(os.environ, POLICY_HTML_DIR=hd, POLICY_GNEWS_DIR=gd, POLICY_DATA_DIR=dd, POLICY_NOW="2026-12-19T09:00:00+09:00")
    p = subprocess.run([sys.executable, os.path.join(HERE, "policy_feed.py")], env=env, capture_output=True, text=True)
    check(p.returncode == 0, "policy_feed.py 실행: %s" % (p.stdout[-400:] + p.stderr[-400:]))
    out = json.load(open(os.path.join(dd, "policy_feed.json"), encoding="utf-8"))
    oid = [r["id"] for r in out["items"]]
    check(oid[:3] == ["156794486", "156794246", "156793785"] or oid[0] == "156794486", "정책브리핑 항목이 먼저: %r" % oid)
    gt = [r for r in out["items"] if r["o"] == "정책브리핑"]
    check(len(gt) == 1 and gt[0]["t"] == "2027년 주택 공급계획 발표" and gt[0]["d"] == "2026-12-17" and gt[0]["u"].endswith("BBB"),
          "구글 뉴스: 같은 제목은 건너뛰고, 다른 언론은 빼고, 꼬리 떼기 %r" % gt)
    check("1" in oid and "2" not in oid, "지난 파일과 합치기(45일 넘은 것 뺌): %r" % oid)
    # 두 번째 실행: 정책브리핑이 막혀 구글 뉴스만 받아도, 지난 파일의 부처 항목과 같은 발표는 다시 늘지 않아야 함
    os.remove(os.path.join(hd, "주택_1.html"))
    p = subprocess.run([sys.executable, os.path.join(HERE, "policy_feed.py")], env=env, capture_output=True, text=True)
    out2 = json.load(open(os.path.join(dd, "policy_feed.json"), encoding="utf-8"))
    check(sorted(r["id"] for r in out2["items"]) == sorted(oid), "구글 뉴스만 받은 날에도 중복이 늘지 않아야 함: %r" % [r["t"][:20] for r in out2["items"]])
finally:
    shutil.rmtree(tmp)

# 3) policy.json 모양
P = json.load(open(os.path.join(ROOT, "policy.json"), encoding="utf-8"))
DAY = re.compile(r"^20\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
SCOPES = {"ALL", "CAP", "NONCAP", "SEOUL12", "GG3", "LAND"}
TAGSET = {"규제", "대출", "세제", "금리", "공급", "대책", "임대차"}
check(DAY.match(P.get("asof", "")), "asof 날짜")
seen = set()
for c in P.get("cards", []):
    cid = c.get("id", "?")
    check(cid not in seen, "카드 id 중복: " + cid)
    seen.add(cid)
    for k in ("id", "date", "tag", "title", "head", "points", "src", "scope"):
        check(k in c and c[k] not in ("", None), "%s: %s 없음" % (cid, k))
    check(DAY.match(c.get("date", "")), "%s: date 모양" % cid)
    check(c.get("tag") in TAGSET, "%s: tag 는 %s 중 하나" % (cid, "·".join(sorted(TAGSET))))
    check(c.get("scope") in SCOPES, "%s: scope 는 %s 중 하나" % (cid, "·".join(sorted(SCOPES))))
    check(isinstance(c.get("points"), list) and all(isinstance(x, str) and x for x in c.get("points", [])), "%s: points 는 글 목록" % cid)
    check(len(c.get("title", "")) <= 60, "%s: 제목은 60자 이하" % cid)
    for x in c.get("dates", []):
        check(DAY.match(x.get("d", "")) and x.get("w"), "%s: dates 항목 모양 %r" % (cid, x))
        check(x.get("scope", "ALL") in SCOPES, "%s: dates scope" % cid)
    for s in c.get("src", []):
        check(s.get("t") and str(s.get("u", "")).startswith("https://"), "%s: 출처는 이름과 https 링크 %r" % (cid, s))
    for f in c.get("feed", []):
        check(re.match(r"^(\d{6,12}|g[0-9a-f]{10})$", str(f)), "%s: feed 는 정책브리핑 newsId 숫자나 policy_feed.json 의 g… id" % cid)
    if "status" in c:
        check(isinstance(c["status"], str) and len(c["status"]) <= 16, "%s: status 는 16자 이하 글" % cid)
dates = [c["date"] for c in P.get("cards", [])]
check(dates == sorted(dates, reverse=True), "카드는 최신순")
for e in P.get("events", []):
    check(DAY.match(e.get("d", "")) and e.get("t") and e.get("k") in ("규제", "발표", "시행", "정책"), "events 모양 %r" % e)
    check(not e.get("c") or e["c"] in seen, "events 의 c 는 있는 카드 id: %r" % e)
for w in P.get("watch", []):
    check(w.get("id") and w.get("what") and w.get("how"), "watch 모양 %r" % w)
    check(not w.get("card") or w["card"] in seen, "watch 의 card 는 있는 카드 id: %r" % w)

if fails:
    print("정책 시험 실패 %d건" % len(fails))
    for f in fails:
        print(" -", f)
    sys.exit(1)
print("정책 시험 통과 · 목록 %d건 읽음 · 카드 %d건 · 일정 %d건 · 감시 %d건" % (len(rows), len(P["cards"]), len(P.get("events", [])), len(P.get("watch", []))))
