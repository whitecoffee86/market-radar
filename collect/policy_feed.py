"""정부 보도자료에서 부동산 정책 발표 모으기(정책브리핑 korea.kr) → data/policy_feed.json

키가 필요 없다. 정책브리핑 보도자료 목록을 검색어별로 최근 21일 치 받아
국토교통부·금융위원회·재정경제부·행정안전부·국세청 등의 부동산 관련 발표만 남긴다.
제목·부처·날짜·원문 링크와 목록에 보이는 첫 줄만 쓰고 본문은 가져오지 않는다.

정책 카드(policy.json)는 사람이(또는 예약 작업이) 이 목록을 보고 확인해서 쓴다.
카드의 feed 에 newsId 를 적으면 화면에서 '카드 있음'으로 묶인다.

환경변수(시험용): POLICY_LIST_URL, POLICY_DATA_DIR, POLICY_NOW(ISO 시각), POLICY_HTML_DIR(받은 HTML 대신 읽을 폴더)

data/policy_feed.json
  asof  : 받은 시각(KST)
  items : [{id newsId, d 날짜, o 부처, t 제목, l 첫 줄(140자), u 원문 링크, c [종류], k 굵직한 발표면 1}]  최근 45일, 최신순
  stats : {q 검색 수, fail 실패 수, seen 본 건수, kept 남긴 건수}
"""
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

LIST = os.environ.get("POLICY_LIST_URL", "https://www.korea.kr/briefing/pressReleaseList.do")
VIEW = "https://www.korea.kr/briefing/pressReleaseView.do?newsId="
DATA = os.environ.get("POLICY_DATA_DIR", "data")
KST = timezone(timedelta(hours=9))
NOW = datetime.fromisoformat(os.environ["POLICY_NOW"]) if os.environ.get("POLICY_NOW") else datetime.now(KST)
SEARCH_DAYS, KEEP_DAYS, PAGES = 21, 45, 2
UA = {"User-Agent": "Mozilla/5.0 (compatible; market-radar/1.0; +https://whitecoffee86.github.io/market-radar/)",
      "Accept-Language": "ko-KR,ko;q=0.9"}

QUERIES = ["부동산", "주택", "아파트", "분양", "청약", "주택담보대출", "가계부채", "토지거래허가", "규제지역", "미분양",
           "취득세", "양도소득세", "종합부동산세", "재산세", "공시가격", "전세", "정비사업", "주택공급"]

DEPTS = {"국토교통부", "금융위원회", "재정경제부", "기획재정부", "행정안전부", "국세청", "국무조정실", "국가데이터처", "금융감독원"}
# 제목에 이 낱말이 있어야 남긴다(국토교통부는 아래 MOLIT 낱말도 인정)
STRONG = re.compile(r"부동산|주택|아파트|분양|청약|전세|전월세|월세|임대차|주담대|DSR|LTV|가계부채|가계대출|토지거래|허가구역|규제지역|"
                    r"조정대상|투기과열|미분양|취득세|양도세|양도소득세|종부세|종합부동산세|재산세|보유세|공시가격|공시지가|재건축|재개발|"
                    r"정비사업|택지|주거|임대주택|공공주택|디딤돌|버팀목|보금자리|주택도시기금|HUG|LH|PF|신도시|입주")
MOLIT = re.compile(r"지가|부동산원|실거래|인허가|착공|준공|건축|도시정비|공급")
DROP = re.compile(r"화재|입찰동향|조달|채용|시상|포상|동정\]|철도|도로|항공|공항|자동차|버스|택시|물류|해운|드론|모빌리티|교통")
TAGS = [
    ("규제", r"토지거래|허가구역|규제지역|조정대상|투기과열|전매|실거주|분양가상한"),
    ("대출", r"대출|DSR|LTV|가계부채|주담대|보증|디딤돌|버팀목|정책모기지|보금자리"),
    ("세제", r"취득세|양도세|양도소득세|종부세|종합부동산세|재산세|보유세|세제|과세|감면|공시가격|공시지가|세법|지방세"),
    ("공급", r"공급|택지|공공주택|정비사업|재건축|재개발|인허가|착공|리츠|PF|신도시|도심"),
    ("임대차", r"전세|월세|전월세|임대차|임대주택|전세사기"),
    ("통계", r"동향|통계|현황|실거래|지가|조사 결과"),
]
KEY = re.compile(r"대책|방안|개편|지정|해제|연장|유지|완화|강화|폐지|신설|의결|통과|DSR|가계부채")   # 굵직한 발표(규제·대출·세제를 바꾸는 것)

A_RE = re.compile(r'<a\b[^>]*href="([^"]*pressReleaseView\.do\?newsId=(\d+)[^"]*)"[^>]*>(.*?)</a>', re.S | re.I)
DATE_RE = re.compile(r"(20\d\d)[-.](\d\d)[-.](\d\d)")


def log(*a):
    print(*a, flush=True)


def text(h):
    """태그를 지운 글. 강조 표시(<em>, <b>, <mark>, <span>)는 붙여 쓰고, 나머지 태그 자리는 띄운다."""
    h = re.sub(r"</?(em|b|strong|mark|span|font|i)\b[^>]*>", "", h, flags=re.I)
    h = re.sub(r"<[^>]+>", " ", h)
    return re.sub(r"\s+", " ", html.unescape(h)).strip()


def parse(page):
    """목록 HTML → [{id, d, o, t, l}]"""
    out = []
    for href, nid, inner in A_RE.findall(page):
        m = re.search(r"<strong\b[^>]*>(.*?)</strong>", inner, re.S | re.I)
        title = text(m.group(1)) if m else ""
        whole = text(inner)
        dm = list(DATE_RE.finditer(whole))
        if not dm:
            continue
        last = dm[-1]
        date = "%s-%s-%s" % last.groups()
        dept = whole[last.end():].strip().split(" ")[0] if whole[last.end():].strip() else ""
        body = whole[:last.start()].strip()
        if not title:                                     # 제목 태그가 없으면 첫 문장 앞부분
            title = body[:80]
        lead = body[len(title):].strip() if body.startswith(title) else body
        lead = re.sub(r"^" + re.escape(title) + r"\s*", "", lead)
        lead = lead.replace("관련 보도자료 내용입니다. 자세한 내용은 첨부파일을 참고하시기 바랍니다.", "").strip(" .")
        out.append({"id": nid, "d": date, "o": dept, "t": title, "l": lead[:140]})
    return out


def keep(it):
    t = it["t"]
    if it["o"] not in DEPTS or DROP.search(t):
        return False
    if STRONG.search(t):
        return True
    return it["o"] == "국토교통부" and bool(MOLIT.search(t))


def tag(it):
    t = it["t"] + " " + it["l"][:60]
    c = [n for n, p in TAGS if re.search(p, it["t"])] or [n for n, p in TAGS if re.search(p, t)]
    it["c"] = c[:3] or ["기타"]
    if KEY.search(it["t"]) and c != ["통계"]:
        it["k"] = 1
    it["u"] = VIEW + it["id"]
    return it


def fetch(q, page, start, end):
    if os.environ.get("POLICY_HTML_DIR"):               # 시험: 받아 둔 HTML
        p = os.path.join(os.environ["POLICY_HTML_DIR"], "%s_%d.html" % (q, page))
        return open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    u = LIST + "?" + urllib.parse.urlencode({"pageIndex": page, "srchWord": q, "startDate": start, "endDate": end, "period": "direct",
                                             "repCodeType": "", "repCode": ""})
    err = ""
    for w in (0, 3, 10):
        time.sleep(w)
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode("utf-8", "replace")
        except Exception as e:
            err = type(e).__name__ + " " + str(getattr(e, "code", ""))
    log("  받기 실패:", q, page, err)
    return None


def main():
    end = NOW.date()
    start = end - timedelta(days=SEARCH_DAYS)
    seen, got, nq, fail, sample = {}, 0, 0, 0, None
    for q in QUERIES:
        for page in range(1, PAGES + 1):
            nq += 1
            h = fetch(q, page, start.isoformat(), end.isoformat())
            if h is None:
                fail += 1
                break
            rows = parse(h)
            if sample is None and rows:
                sample = rows[0]
            new = [r for r in rows if r["id"] not in seen]
            for r in rows:
                seen[r["id"]] = r
            got += len(rows)
            if len(rows) < 10 or not new:
                break
            time.sleep(0.6)
    log("검색 %d번(실패 %d) · 목록 %d건 · 서로 다른 발표 %d건" % (nq, fail, got, len(seen)))
    if sample:
        log("  첫 항목 읽은 모양:", json.dumps(sample, ensure_ascii=False)[:300])
    if nq and fail == nq:
        log("정책브리핑을 하나도 받지 못했습니다. 지난 파일을 그대로 둡니다.")
        return 1
    if not seen:
        log("목록에서 보도자료를 하나도 읽지 못했습니다(화면 구조가 바뀌었을 수 있음). 지난 파일을 그대로 둡니다.")
        return 1

    kept = [tag(r) for r in seen.values() if keep(r)]
    path = os.path.join(DATA, "policy_feed.json")
    old = []
    if os.path.exists(path):
        try:
            old = json.load(open(path, encoding="utf-8")).get("items", [])
        except Exception:
            old = []
    cut = (end - timedelta(days=KEEP_DAYS)).isoformat()
    by = {r["id"]: r for r in old if r.get("d", "") >= cut}
    for r in kept:
        by[r["id"]] = r
    items = sorted(by.values(), key=lambda r: (r["d"], r["id"]), reverse=True)
    os.makedirs(DATA, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"asof": NOW.isoformat(timespec="minutes"), "items": items,
                   "stats": {"q": nq, "fail": fail, "seen": len(seen), "kept": len(kept)}}, f, ensure_ascii=False, separators=(",", ":"))
    by_o = {}
    for r in kept:
        by_o[r["o"]] = by_o.get(r["o"], 0) + 1
    log("남긴 발표 %d건 %s · 파일 %d건(최근 %d일)" % (len(kept), by_o, len(items), KEEP_DAYS))
    for r in items[:8]:
        log("  %s %s %s%s" % (r["d"], r["o"], r["t"][:60], " ★" if r.get("k") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
