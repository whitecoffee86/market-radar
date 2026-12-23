"""permits.py 시험: 건축HUB 를 부르지 않고 지어낸 줄로 대지 묶기·청약홈 맞추기·분류를 본다."""
import datetime as dt
import io
import os
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["PERMIT_NOW"] = "2026-12-23T09:00:00"
import permits as P  # noqa: E402

today = P.now()

# ① 블록 이름
for src, want in [(("양주회천지구", "A-18BL", ""), "A18"), (("동탄2택지개발지구 A38블록", "", ""), "A38"), (("옥정지구", "A-4(2)", ""), "A4(2)"),
                  (("평택고덕화지구 A56BL", "", ""), "A56"), (("고덕국제화계획지구", "A-56BL", ""), "A56"), (("양주신도시(회천) 택지개발지구", "주복2BL", ""), "주복2"),
                  (("평택고덕 국제화계획지구", "Aab-13BL", ""), "AAB13"), (("양주신도시(회천) 택지개발지구", "A10-1BL", ""), "A10-1".replace("-", "")),
                  (("", "", ""), ""), (("경기도 용인시 구성읍 보정리 1161", "", ""), "")]:
    assert P.block_token(*src) == want, (src, P.block_token(*src), want)

# ② 코드표
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("code.txt", "법정동코드\t법정동명\t폐지여부\n4100000000\t경기도\t존재\n4163000000\t경기도 양주시\t존재\n4163011600\t경기도 양주시 덕계동\t존재\n"
                           "4159012900\t경기도 화성시 오산동\t폐지\n4136025321\t경기도 남양주시 진접읍 장현리\t존재\n".encode("cp949"))
codes = P.parse_codes(buf.getvalue())
assert codes == {"4163011600": "경기도 양주시 덕계동", "4136025321": "경기도 남양주시 진접읍 장현리"}, codes


def row(pk, hh, ap, nm="", bun="0000", ji="0000", gb="0", sp=" ", bl=" ", ss=" ", st=" ", us=" ", ud=" ", pu="공동주택", dn=5, cr="20261101"):
    return {"mgmHsrgstPk": pk, "platGbCd": gb, "bun": bun, "ji": ji, "splotNm": sp, "block": bl, "lot": " ", "bldNm": nm, "purpsCdNm": pu, "mainBldCnt": dn,
            "totHhldCnt": hh, "apprvDay": ap, "stcnsSchedDay": ss, "stcnsDay": st, "useInsptSchedDay": us, "useInsptDay": ud, "crtnDay": cr}


rows = [
    row(1, 1595, "20231218", "양주시 덕계공업지구 복합용지2 공동주택", bun="0152", ss="20250801", us="20290228"),      # 청약홈에 있음 → 분양함
    row(2, 1335, "20261008", "양주회천지구 A7블록 공동주택", gb="2", sp="양주회천지구", bl="A7블록", ss="20270501", us="20300831"),   # 대기
    row(3, 1048, "20260601", "양주 회천지구 주복2BL 공동주택", gb="2", sp="양주신도시(회천) 택지개발지구", bl="주복2BL", ss="20270415", us="20300831"),
    row(4, 361, "20251204", "○○공동주택", gb="2", sp="양주회천지구", bl="A8블럭", ss="20260601", us="20290501"),          # 블록으로 청약홈과 맞음
    row(5, 621, "20230222", "회천중앙역 대광로제비앙", bun="0930", ss="20231006", st="20231006"),                         # 착공함
    row(6, 1474, "20230228", "LH아파트", gb="2", sp="양주회천지구", bl="A25블록", ss="20230630", us="20260630"),             # 준공 예정일 지남 → 낡은 기록
    row(7, 2038, "20180202", "e편한세상", bun="1095", us="20241130"),                                                       # 2019년 전 승인
    row(8, 0, "20260710", "", bun="1095", pu=" ", st="20241021", ud="20260928"),                                          # 같은 대지의 행위 줄(세대 0)
    row(9, 880, "20181231", "양주덕계[양주회천A-15BL]", gb="2", sp="양주회천택지개발지구", bl="A-15BL", ss="20210619", us="20230831"),
    row(10, 880, "20260202", "양주덕계[양주회천A-15BL]", gb="2", sp="양주회천택지개발지구", bl="A-15BL"),                    # 같은 블록의 변경 승인 → 한 사업
    row(11, 724, "20230615", "양주시 덕계지구 공동주택", bun="0707", ji="0001", ss="20240828", us="20270910"),              # 공고 없음 · 착공 예정일 1년 넘게 지남
    row(12, 400, "20250301", "행복주택", gb="2", sp="양주회천지구", bl="A30블록", ss="20270301", us="20290301"),              # 임대
    row(13, 25, "20260101", "작은 빌라", bun="0010"),                                                                        # 30세대 미만
    row(14, 500, "20200101", "다 지은 단지", bun="0500", ss="20200601", us="20230101"),
    row(15, 500, "20250101", "다 지은 단지", bun="0500"),                                                                    # 다 짓고 난 뒤의 변경 승인
    row(16, 0, "20250301", "", bun="0500", pu=" ", ud="20250401"),                                                         # 같은 대지에 사용검사가 적힌 줄
    row(17, 1001, "19960501", "강변아파트", bun="0600", ud="19980301"),                                                      # 옛 단지
    row(18, 1113, "20260301", "강변아파트", bun="0600", ss="20290601", us="20330101"),                                       # 같은 대지에 새 승인(이름만으로는 재건축·리모델링인지 모름)
]
lots = {l["k"]: l for l in P.derive(rows)}
assert set(lots) == {"J0152-0000", "BA7", "B주복2", "BA8", "J0930-0000", "BA25", "BA15", "J0707-0001", "BA30", "J0500-0000", "J0600-0000"}, sorted(lots)
assert lots["BA15"]["a0"] == "20181231" and lots["BA15"]["a1"] == "20260202" and lots["BA15"]["pk"][0] == "10", lots["BA15"]
assert lots["J0930-0000"]["st"] == "20231006" and lots["BA7"]["h"] == 1335 and lots["BA7"]["tk"] == "A7"

# ③ 청약홈과 맞추기
sold = P.Sold([
    {"geo": "31260", "name": "지웰 엘리움 양주 덕계역(2회차)", "addr": "경기도 양주시 덕계동 152번지 일원(양주 덕계공업지구 특별계획구역 복합용지2BL)", "units": 240},
    {"geo": "31260", "name": "양주 회천지구 A-8BL 로제비앙 엘가", "addr": "경기도 양주시 회정동 양주신도시 회천지구 A8블록", "units": 361},
    {"geo": "31260", "name": "양주회천지구 A-26블록 공공분양주택", "addr": "경기도 양주시 덕정동 일원 양주신도시 택지개발지구 내 A-26블록", "units": 792},
    {"geo": "31130", "name": "다른 시 A-7블록", "addr": "경기도 남양주시 진접읍 A7블록", "units": 1335},
])
place = "경기도 양주시 덕계동"
m = {k: sold.match(l, "31260", place) for k, l in lots.items()}
assert m["J0152-0000"] and "지웰" in m["J0152-0000"]["name"], m
assert m["BA8"] and "로제비앙" in m["BA8"]["name"] and m["BA8"]["units"] == 361, m
assert m["BA7"] is None and m["B주복2"] is None and m["J0707-0001"] is None and m["BA15"] is None, m

# ④ 분류
split = {"2": [1013, 0, 322], "12": [0, 0, 400], "6": [0, 1048, 426]}
st = {k: P.classify(l, next((split[p] for p in l["pk"] if p in split), None), m[k], today) for k, l in lots.items()}
assert st["BA7"] == ("wait", "m") and st["B주복2"] == ("wait", "m"), st
assert st["J0152-0000"][0] == "sold" and st["BA8"][0] == "sold" and st["J0930-0000"][0] == "built", st
assert st["BA25"] == ("stale", "p") and st["BA30"] == ("rent", "r"), st
assert st["J0707-0001"] == ("late", "m"), st
assert st["BA15"] == ("late", "m") and lots["BA15"]["us"] == "", st           # 옛 일정은 지났고 2026년에 다시 승인만 → 확실하지 않은 쪽
assert st["J0500-0000"][0] == "built", st
assert lots["J0600-0000"]["re"] == 1 and lots["BA7"]["re"] == 0 and st["J0600-0000"] == ("wait", "j"), (lots["J0600-0000"], st["J0600-0000"])   # 옛 단지가 있던 대지 → 정비 쪽

# ⑤ 동별개요 세대 나누기
sp = P.split_of([{"mgmHsrgstPk": "2", "hhldCntCvlLotou": 500}, {"mgmHsrgstPk": "2", "hhldCntCvlLotou": 513, "hhldCntPubRentTot": 0, "hhldCntCvlRent": 322},
                 {"mgmHsrgstPk": "6", "hhldCntPubLotou": "1048", "hhldCntPubRent_10": 426}])
assert sp == {"2": [1013, 0, 322], "6": [0, 1048, 426]}, sp

# ⑥ 화면용 파일
state = {"v": P.STATE_V, "codes": {"4163011600": {"d": "20261223", "n": len(rows), "lots": list(lots.values())}}, "dong": split}
import tempfile  # noqa: E402

P.OUT = Path(tempfile.mkdtemp())            # 좌표 캐시는 임시 폴더에
out = P.build(state, {"4163011600": "경기도 양주시 덕계동", "4163011700": "경기도 양주시 회정동"}, {"41630": "31260"}, sold, today)
asked = []


def fake_ask(q):
    asked.append(q)
    return {"경기도 양주시 덕계동 707-1": (127.05012, 37.82511), "경기도 양주시 덕계동": (127.06, 37.83)}.get(q)


gs = P.locate(out, fake_ask)
assert gs == {"exact": 1, "dong": 4, "none": 0, "asked": 3}, gs          # 번지 2곳(1곳은 못 찾아 동 중심) + 동 이름 1번
assert sorted(asked) == ["경기도 양주시 덕계동", "경기도 양주시 덕계동 600", "경기도 양주시 덕계동 707-1"], asked
assert out["done"] == 1 and out["total"] == 2 and out["cov"]["31260"] == [1, 2], out["cov"]
L = out["by"]["31260"]
assert [r[0] for r in L] == ["강변아파트", "양주 회천지구 주복2BL 공동주택", "양주회천지구 A7블록 공동주택", "양주덕계[양주회천A-15BL]", "양주시 덕계지구 공동주택"], [r[0] for r in L]   # 분양 세대 많은 순, 예정일 지난 곳은 뒤
L = L[1:]
assert [r[9] for r in L] == [0, 0, 1, 1], L
assert L[1][1] == "덕계동" and L[1][3] == 1335 and L[1][4] == 1013 and L[1][5] == "202610" and L[1][6] == "202705" and L[1][9] == 0 and L[1][10] == 1 and L[1][11] == 0, L[1]
assert out["jr"] is None and out["jrN"] == 0, (out["jr"], out["jrN"])
assert L[3][2] == "707-1번지" and L[3][9] == 1 and L[3][12:] == [37.82511, 127.05012, 0], L[3]
assert all(len(r) == 15 for r in out["by"]["31260"]) and len(out["cols"]) == 15
ap = [r for r in out["by"]["31260"] if r[14]]
assert len(ap) == 4 and len({(r[12], r[13]) for r in ap}) == 4 and all(abs(r[12] - 37.83) < 0.004 and abs(r[13] - 127.06) < 0.005 for r in ap), ap   # 동 중심 둘레에 벌려 놓음
asked.clear()
out2 = P.build(state, {"4163011600": "경기도 양주시 덕계동", "4163011700": "경기도 양주시 회정동"}, {"41630": "31260"}, sold, today)
assert P.locate(out2, fake_ask)["asked"] == 1 and asked == ["경기도 양주시 덕계동 600"], asked       # 찾은 곳은 다시 묻지 않고, 못 찾은 곳은 한 번 더
assert out2["by"] == out["by"]
asked.clear()
out3 = P.build(state, {"4163011600": "경기도 양주시 덕계동", "4163011700": "경기도 양주시 회정동"}, {"41630": "31260"}, sold, today)
assert P.locate(out3, fake_ask)["asked"] == 0 and P.locate(P.build(state, {"4163011600": "경기도 양주시 덕계동"}, {"41630": "31260"}, sold, today), None)["exact"] == 1   # 두 번 못 찾으면 그만 · 키가 없어도 찾아 둔 좌표는 씀
assert out["count"]["sold"] == 2 and out["count"]["rent"] == 1, out["count"]

# ⑦ 받을 순서: 안 받은 동 → 오래된 곳 → 안 받은 리
state2 = {"codes": {"4163011600": {"d": "20261201", "lots": [1]}, "4163011700": {"d": "20261220", "lots": []}}}
o = P.order(["4163011600", "4163011700", "4163011800", "4136025321", "1168010300", "4711010100", "4711025021"], state2, today)
assert o == ["4163011800", "4136025321", "1168010300", "4711010100", "4163011600", "4711025021"], o      # 수도권(동 → 리) → 다른 시도 동 → 오래된 곳 → 다른 시도 리
# ⑧ 리모델링(늘어나는 세대만 분양)·이름에 임대·옛 착공 예정일
lot = dict(lots["BA7"], n="수지초입마을아파트", h=1715, ss="20261201", a1="20240829")
assert P.classify(lot, [95, 0, 0], None, today) == ("wait", "j")
assert P.classify(dict(lot, n="용인 상현 LH매입임대주택", h=96), [96, 0, 0], None, today) == ("rent", "r")
assert P.classify(dict(lots["BA7"], a1="20251201", ss="20250901", us="20281201"), None, None, today)[0] == "wait"       # 승인보다 앞선 착공 예정일은 안 본다
assert P.classify(dict(lots["BA7"], a1="20240101", ss="", us="20290101"), None, None, today)[0] == "wait"
assert P.classify(dict(lots["BA7"], a1="20230101", ss="", us=""), None, None, today)[0] == "late"
# ⑨ 정비·조합: 이미 분양한 같은 종류 단지의 '공급 ÷ 승인 세대' 중앙값으로 일반분양을 어림한다
jl = [dict(lots["J0707-0001"], k="J%04d-0000" % i, bun="%04d" % i, ji="0000", n="시험%d구역 주택재개발 정비사업" % i, h=1000, a1="20240101", ss="20240601", us="20290101", pk=["j%d" % i]) for i in range(1, 17)]
jl.append(dict(lots["BA7"], k="J0999-0000", bun="0999", ji="0000", n="대기구역 주택재개발 정비사업", h=2000, pk=["jw"], tk=""))
sold_j = P.Sold([{"geo": "31260", "name": "시험%d구역 자이" % i, "addr": "경기도 양주시 덕계동 %d번지 일원" % i, "units": 300 + 10 * i} for i in range(1, 17)])
outj = P.build({"v": P.STATE_V, "codes": {"4163011600": {"d": "20261223", "n": 1, "lots": jl}}, "dong": {}}, {"4163011600": "경기도 양주시 덕계동"}, {"41630": "31260"}, sold_j, today)
assert outj["jrN"] == 16 and outj["jr"] == 0.39, (outj["jr"], outj["jrN"])
P.locate(outj, None)
assert outj["by"]["31260"] == [["대기구역 주택재개발 정비사업", "덕계동", "999번지", 2000, 780, "202610", "202705", "203008", "j", 0, 0, 1, 37.83, 127.06, 1]], outj["by"]   # 번지 좌표가 없으면 동 중심(혼자면 그대로)
# ⑩ 좌표 서버가 답하지 않으면 '못 찾음'으로 치지 않고 다음 실행으로 넘긴다
P.OUT = Path(tempfile.mkdtemp())


def dead_ask(q):
    raise P.GeoFail("timeout")


o4 = P.build(state, {"4163011600": "경기도 양주시 덕계동"}, {"41630": "31260"}, sold, today)
said, P.log = [], lambda m: said.append(m)          # 시험에서는 경고 줄을 찍지 않는다
g4 = P.locate(o4, dead_ask)
P.log = print
assert len(said) == 1 and "다음 실행에서 다시" in said[0], said
assert g4["asked"] == 0 and g4["none"] == 5 and P.load("permit_geo.json").get("miss") == {}, (g4, P.load("permit_geo.json"))
assert all(r[12:] == [None, None, 0] for r in o4["by"]["31260"])
print("permits 시험 통과:", len(lots), "개 대지 ·", {k: v[0] for k, v in st.items()})
