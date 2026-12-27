"""뉴스 수집 시험: 가짜 RSS 로 주제 분류, 중복 제거, 지역 붙이기, 오래된 기사 빼기."""
import json, os, subprocess, sys, tempfile, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
NOW = "2026-12-18T16:00:00+09:00"


def item(t, src, day, hour=9):
    return ("<item><title>%s - %s</title><link>https://news.example/%d</link><pubDate>%s</pubDate><source url=\"https://%s.example\">%s</source></item>"
            % (t, src, abs(hash(t)) % 99999, "%s, %02d Dec 2026 %02d:00:00 GMT" % ("Thu", day, hour), "s", src))


FEEDS = {
    "아파트 분양": [item("수원 영통구 새 아파트 1순위 마감", "가신문", 17), item("[단독] 전주 대비 청약 열기 식어", "나일보", 16),
                 item("오래된 분양 소식", "다일보", 2)],
    "미분양 아파트": [item("대구 미분양 3천가구 아래로", "라경제", 15), item("수원 영통구 새 아파트 1순위 마감", "마신문", 17, 12)],
    "주택담보대출": [item("주담대 금리 5% 육박", "바일보", 17)],
    "부동산 대책": [item("서울 전역·경기 12곳 토허구역 6개월 연장", "가일보", 17, 3), item("[속보] 서울 전역·경기 12곳 토허구역 6개월 연장…내년 6월까지", "나신문", 17, 5),
                item("“규제 안 푼다”…서울 전역·경기 12곳 토허구역 6개월 연장", "다신문", 17, 7)],
    "인천 아파트": [item("인천 서구 청라 분양 흥행", "사신문", 16), item("고양이 카페 열풍", "아일보", 16), item("송도 집값 반등", "자일보", 15)],
    "대전 아파트": [item("대전 도안동 새 아파트 264가구 공급", "너일보", 16)],
    "광주광역시 아파트": [item("광주광역시 광산구 신규 분양", "차일보", 14)],
    "서울 아파트": [item("서울 아파트값 3주 연속 하락", "하일보", 16), item("서울-강원 축구 16강 맞대결", "거일보", 16)],
    "경기 아파트": [item("화성 동탄 집값 들썩", "카일보", 14), item("경기 화성 동탄 신고가", "타일보", 13), item("강화 대책 나온다", "파일보", 13)],
}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))["q"]
        body = "".join(x for k, v in FEEDS.items() if q.startswith(k) for x in v)
        b = ("<?xml version='1.0' encoding='UTF-8'?><rss><channel>" + body + "</channel></rss>").encode("utf-8")
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b)


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp()
e = dict(os.environ, NEWS_RSS_URL="http://127.0.0.1:%d/rss" % srv.server_port, NEWS_DATA_DIR=tmp, NEWS_NOW=NOW,
         GEO_JSON=os.path.join(HERE, "..", "geo.json"))
# 주제 검색어의 첫 낱말로 가짜 피드를 고른다
import news  # noqa: E402  (검색어 확인용)
assert news.TOPICS[1][1].startswith("아파트 분양") and news.TOPICS[2][1].startswith("미분양 아파트") and news.TOPICS[3][1].startswith("주택담보대출")
r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "news.py")], env=e, capture_output=True, text=True)
assert r.returncode == 0, r.stdout + r.stderr
d = json.load(open(os.path.join(tmp, "news.json"), encoding="utf-8"))
by = {x["t"]: x for x in d["items"]}
assert "오래된 분양 소식" not in by                                     # 10일 넘은 기사
a = by["수원 영통구 새 아파트 1순위 마감"]
assert a["c"] == ["sale"] and a["s"] == "가신문" and a["d"].startswith("2026-12-17T18:00"), a   # 중복은 하나로, 처음 시각
assert "31014" in a["g"] and "31" in a["g"], a["g"]
assert by["[단독] 전주 대비 청약 열기 식어"]["g"] == [], by["[단독] 전주 대비 청약 열기 식어"]["g"]   # '전주'는 시도 없이 붙이지 않음
assert "고양이 카페 열풍" not in by                                       # 부동산과 상관없는 기사 뺌(고양시로 붙지도 않음)
assert by["송도 집값 반등"]["g"] == ["23"], by["송도 집값 반등"]["g"]           # 인천 검색에서만 나와 인천으로
assert "23080" in by["인천 서구 청라 분양 흥행"]["g"], by["인천 서구 청라 분양 흥행"]["g"]
assert "24050" in by["광주광역시 광산구 신규 분양"]["g"], by["광주광역시 광산구 신규 분양"]["g"]
assert by["화성 동탄 집값 들썩"]["g"] == ["31"], by["화성 동탄 집값 들썩"]["g"]    # '화성'만으로는 시군구를 붙이지 않고 경기 검색이라 경기
assert "31240" in by["경기 화성 동탄 신고가"]["g"]
assert by["강화 대책 나온다"]["g"] == ["31"]                              # 인천 강화군으로 붙이지 않음
assert "22" in by["대구 미분양 3천가구 아래로"]["g"] and by["주담대 금리 5% 육박"]["c"] == ["loan"]
assert by["대전 도안동 새 아파트 264가구 공급"]["g"] == ["25"], by["대전 도안동 새 아파트 264가구 공급"]["g"]   # '도안동'의 '안동'은 안동시가 아님
assert d["items"][0]["d"] >= d["items"][-1]["d"]
t = [x for x in d["items"] if "토허구역" in x["t"]]
assert len(t) == 1 and t[0]["n"] == 3 and t[0]["s"] == "가일보" and t[0]["c"] == ["policy"], t   # 같은 소식은 처음 기사 하나로
assert "서울-강원 축구 16강 맞대결" not in by                              # 부동산과 상관없는 기사 뺌
assert by["서울 아파트값 3주 연속 하락"]["c"] == ["market"] and "n" not in by["서울 아파트값 3주 연속 하락"]
print("뉴스 시험 통과 · 기사", len(d["items"]))

# ── 중요도 점수 ──
S = lambda title, src="", n=1: news.score(title, src, n)[0]
assert S("LH, 수도권 민간택지 미분양 매입확약 시행", "브릿지경제", 23) >= 55 and news.score("LH, 수도권 민간택지 미분양 매입확약 시행", "", 23)[1] == "정부 대책"
assert S("서울 아파트값 4주 연속 하락…낙폭 0.11%로 확대", "연합뉴스", 12) >= news.STAR
assert S("충남경제자유구역 81% 토지거래허가구역 지정…27일부터 3년간") >= news.STAR
assert S("이찬진 금감원장 내년에도 가계대출 총량규제 유효", "SBS Biz") >= news.STAR
assert S("'반도체 호재' 경기 남부도 청약 한파…21곳 중 15곳 1순위 미달", "뉴스1", 5) >= news.STAR
assert news.score("'반도체 호재' 경기 남부도 청약 한파…21곳 중 15곳 1순위 미달")[1] == "청약 결과"      # '남부도'의 '부도'로 건설업 위험이 붙지 않는다
assert S("자이에스앤디, '용인리버블자이르네' 내년 1월 분양", "뉴스핌", 2) > S("○○건설, '용인리버블파크' 내년 1월 분양", "뉴스핌", 2)   # 우리 회사
assert S("은행 중소기업 대출 연체율 3.5배 급등…경기부진으로 상환 능력 약화") > news.DROP      # '경기부진'의 '기부'로 깎지 않는다
assert S("외국인 관광객 3000만명 목표…지방 부동산에 호재일까", "중기이코노미") < news.STAR
assert S("계약금 5% ‘산곡역 자이힐스테이트&하늘채’ 줍줍 분양", "브런치") < news.STAR                    # 블로그 + 분양 광고
for bad in ("베트남 부동산 시장, ‘중저가 주택’ 공급 확대가 거래 살릴 열쇠", "광복회 대구지부·한국부동산원, 대구독립유공자 후손 김장 전달",
            "A 씨 “청와대 세종집무실 입주도 허언 가까워”… 대학가 탄핵소추 규탄 속 동력 약화 우려", "더욱 조여오는 호주 주택대출자 ‘모기지 족쇄’"):
    assert S(bad) < news.DROP, (bad, S(bad))
assert all("w" in x for x in d["items"])
top = by["서울 전역·경기 12곳 토허구역 6개월 연장"]
assert top["w"] >= news.STAR and top["y"] == "규제 지역" and "k" not in top, top           # 세 곳이 같이 다룬 규제 소식 → ⭐
assert by["대전 도안동 새 아파트 264가구 공급"]["w"] < news.STAR and "y" not in by["대전 도안동 새 아파트 264가구 공급"]
# 같은 사안의 ⭐ 기사는 하나만 앞에 선다
import datetime as _dt
_x = lambda t, w, h: {"t": t, "w": w, "d": _dt.datetime(2026, 12, 20, h)}
_L = [_x("공시가격 안 올라도 향후 5년간 종부세 5조원 이상 증가", 32, 9), _x("공시가격 안 올라도 종부세 5조 더 걷힌다…5년간 세 부담 ‘눈덩이’", 38, 10),
      _x("서울 아파트값 4주 연속 하락…낙폭 확대", 48, 11), _x("대구 미분양 3천가구 아래로", 20, 12)]
news.mark_related(_L)
assert _L[0].get("k") == 1 and _L[1].get("r") == 1 and "k" not in _L[1] and "k" not in _L[2] and "k" not in _L[3], _L
print("중요도 시험 통과")
