"""poi.py 시험 — 네트워크 없이 가짜 Overpass·공공데이터 응답으로 노선 붙이기, 남한 걸러내기, 학교·병원 읽기를 본다."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import poi  # noqa: E402


def check(c, msg):
    if not c:
        raise SystemExit("실패: " + msg)


# 남한 걸러내기
check(poi.in_south(127.03, 37.50), "강남은 남한")
check(poi.in_south(126.53, 33.38), "제주는 남한")
check(poi.in_south(126.45, 37.75), "강화는 남한")
check(not poi.in_south(126.55, 37.97), "개성은 북한")
check(not poi.in_south(125.75, 39.03), "평양은 범위 밖")
check(not poi.in_south(129.3, 34.4), "대마도는 뺀다")
check(poi.in_south(128.47, 38.38), "고성(간성)은 남한")
check(poi.in_south(127.06, 37.90), "동두천은 남한")

# 노선 이름
L = poi.line_label
check(L({"route": "subway", "ref": "2", "name": "서울 지하철 2호선: 외선순환"}) == "2호선", "2호선")
check(L({"route": "subway", "ref": "3", "name": "수도권 전철 3호선: 대화 → 오금"}) == "3호선", "3호선")
check(L({"route": "train", "ref": "수인·분당", "name": "수인·분당선: 고색 → 왕십리"}) == "수인분당선", "수인분당선")
check(L({"route": "train", "ref": "GTX-A", "name": "GTX-A: 운정중앙 → 서울역"}) == "GTX-A", "GTX-A")
check(L({"route": "train", "name": "경부선 KTX: 서울 → 부산"}) == "KTX", "KTX")
check(L({"route": "train", "name": "경부선 SRT: 수서 → 부산"}) == "SRT", "SRT")
check(L({"route": "train", "name": "경부선 무궁화호 (필수정차): 서울 → 부산"}) is None, "무궁화 제외")
check(L({"route": "subway", "ref": "1", "name": "부산 도시철도 1호선: 다대포해수욕장 → 노포"}) == "부산 1호선", "부산 1호선")
check(L({"route": "train", "ref": "AREX", "name": "AREX"}) == "공항철도", "공항철도")

# 역에 노선 붙이기: 강남(2호선 노드·신분당 노드 따로), 정차 위치는 역 노드에서 조금 떨어져 있다
els = [
    {"type": "node", "id": 1, "lon": 127.0276, "lat": 37.4979, "tags": {"railway": "station", "station": "subway", "name": "강남"}},
    {"type": "node", "id": 2, "lon": 127.0283, "lat": 37.4966, "tags": {"railway": "station", "station": "subway", "name": "강남"}},
    {"type": "node", "id": 3, "lon": 127.0365, "lat": 37.5007, "tags": {"railway": "station", "station": "subway", "name": "역삼"}},
    {"type": "node", "id": 4, "lon": 126.55, "lat": 37.97, "tags": {"railway": "station", "station": "train", "name": "개성"}},
    {"type": "node", "id": 5, "lon": 126.9708, "lat": 37.5547, "tags": {"railway": "station", "station": "train", "name": "서울역"}},
    {"type": "node", "id": 11, "lon": 127.0278, "lat": 37.4981, "tags": {"railway": "stop", "name": "강남"}},
    {"type": "node", "id": 12, "lon": 127.0285, "lat": 37.4964, "tags": {"railway": "stop", "name": "강남"}},
    {"type": "node", "id": 13, "lon": 127.0367, "lat": 37.5006, "tags": {"railway": "stop", "name": "역삼"}},
    {"type": "node", "id": 15, "lon": 126.9712, "lat": 37.5550, "tags": {"railway": "stop", "name": "서울"}},
    {"type": "node", "id": 16, "lon": 127.1000, "lat": 37.3000, "tags": {"railway": "stop", "name": "새역"}},
    {"type": "relation", "id": 100, "tags": {"route": "subway", "ref": "2", "name": "서울 지하철 2호선: 내선순환", "colour": "#00A23F"},
     "members": [{"type": "node", "ref": 11, "role": "stop"}, {"type": "node", "ref": 13, "role": "stop"}]},
    {"type": "relation", "id": 101, "tags": {"route": "train", "ref": "신분당", "name": "신분당선: 신사 → 광교", "colour": "#D4003B"},
     "members": [{"type": "node", "ref": 12, "role": "stop_entry_only"}, {"type": "node", "ref": 16, "role": "stop"}]},
    {"type": "relation", "id": 102, "tags": {"route": "train", "name": "경부선 KTX: 서울 → 부산"},
     "members": [{"type": "node", "ref": 15, "role": "stop"}]},
    {"type": "relation", "id": 103, "tags": {"route": "train", "name": "경부선 무궁화호: 서울 → 부산"},
     "members": [{"type": "node", "ref": 15, "role": "stop"}]},
]
st, col = poi.build_stations(els)
rows = {r[1]: r for r in poi.station_rows(st)}
check(set(rows) == {"강남", "역삼", "서울", "새"}, f"역 목록 {sorted(rows)}")
check(rows["강남"][0] == "s" and rows["강남"][4] == "2호선|신분당선", f"강남 환승 {rows['강남']}")
check(rows["역삼"][4] == "2호선", "역삼")
check(rows["서울"][0] == "r" and rows["서울"][4] == "KTX", f"서울역 KTX {rows['서울']}")
check(rows["새"][4] == "신분당선", "역 노드 없는 정차 위치도 역으로")
check(col == {"2호선": "#00A23F", "신분당선": "#D4003B"}, f"노선 색 {col}")

# 마트·백화점
m = poi.mart_rows([
    {"type": "node", "lon": 127.06, "lat": 37.51, "tags": {"shop": "department_store", "name": "현대백화점 무역센터점"}},
    {"type": "way", "center": {"lon": 127.04, "lat": 37.50}, "tags": {"shop": "supermarket", "name": "이마트 역삼점"}},
    {"type": "node", "lon": 127.041, "lat": 37.5001, "tags": {"shop": "supermarket", "name": "이마트 역삼점"}},
    {"type": "node", "lon": 127.03, "lat": 37.49, "tags": {"shop": "supermarket", "name": "홈플러스 익스프레스 강남점"}},
    {"type": "node", "lon": 127.03, "lat": 37.49, "tags": {"shop": "supermarket", "name": "동네마트"}},
])
check([r[0] for r in m] == ["D", "M"], f"마트 {m}")

# 학교(OSM)
s = poi.osm_school_rows([
    {"type": "node", "lon": 127.05, "lat": 37.50, "tags": {"amenity": "school", "name": "대치초등학교"}},
    {"type": "way", "center": {"lon": 127.06, "lat": 37.49}, "tags": {"amenity": "school", "name": "대청중학교"}},
    {"type": "node", "lon": 127.06, "lat": 37.50, "tags": {"amenity": "school", "name": "휘문고등학교"}},
    {"type": "node", "lon": 127.06, "lat": 37.50, "tags": {"amenity": "school", "name": "정상수학학원"}},
])
check([r[0] for r in s] == ["e", "m", "h"], f"학교 {s}")


# 공공데이터: 학교·병원 응답 읽기
class FakeGet:
    def __init__(self, pages):
        self.pages = pages
        self.urls = []

    def __call__(self, url, timeout=60):
        self.urls.append(url)
        return self.pages.pop(0)


school_page = json.dumps({"response": {"body": {"totalCount": "2", "items": [
    {"schoolNm": "서울대치초등학교", "schoolSe": "초등학교", "latitude": "37.4995", "longitude": "127.0587", "operSttus": "운영"},
    {"schoolNm": "폐교중학교", "schoolSe": "중학교", "latitude": "37.4", "longitude": "127.0", "operSttus": "폐교"}]}}})
poi.http_get = FakeGet([school_page])
r = poi.school_rows_api("KEY")
check(r == [["e", "서울대치초등학교", 127.0587, 37.4995, ""]], f"학교 API {r}")

hosp = lambda name, cl: (f"<response><body><items><item><yadmNm>{name}</yadmNm><clCdNm>{cl}</clCdNm><XPos>127.0857</XPos>"
                          f"<YPos>37.4882</YPos></item></items><totalCount>1</totalCount></body></response>")
poi.http_get = FakeGet([hosp("삼성서울병원", "상급종합"), hosp("강남세브란스병원", "종합병원")])
r = poi.hospital_rows_api("KEY")
check([x[1] for x in r] == ["삼성서울병원", "강남세브란스병원"] and r[0][4] == "상급종합", f"병원 API {r}")

# 노선 경로: 같은 선로를 두 방향 관계가 함께 써도 한 번만, KTX 는 빼고, 곧은 선은 줄인다
geo = lambda pts: [{"lat": y, "lon": x} for x, y in pts]
els = [
    {"type": "relation", "id": 1, "tags": {"route": "subway", "ref": "2", "name": "서울 지하철 2호선: 내선순환", "colour": "#00A23F"},
     "members": [{"type": "way", "ref": 10, "role": ""}, {"type": "way", "ref": 11, "role": ""}, {"type": "way", "ref": 12, "role": "platform"}]},
    {"type": "relation", "id": 2, "tags": {"route": "subway", "ref": "2", "name": "서울 지하철 2호선: 외선순환", "colour": "#00A23F"},
     "members": [{"type": "way", "ref": 10, "role": ""}]},
    {"type": "relation", "id": 3, "tags": {"route": "train", "name": "경부선 KTX: 서울 → 부산"}, "members": [{"type": "way", "ref": 13, "role": ""}]},
    {"type": "way", "id": 10, "geometry": geo([(127.00, 37.50), (127.01, 37.50), (127.02, 37.50), (127.03, 37.5001)])},
    {"type": "way", "id": 11, "geometry": geo([(127.03, 37.50), (127.03, 37.51)])},
    {"type": "way", "id": 12, "geometry": geo([(127.0, 37.4), (127.0, 37.41)])},
    {"type": "way", "id": 13, "geometry": geo([(126.97, 37.55), (127.0, 37.3)])},
]
L = poi.build_lines(els)
check(set(L) == {"2호선"}, f"노선 {set(L)}")
check(len(L["2호선"]["p"]) == 2 and L["2호선"]["p"][0] == [127.0, 37.5, 127.03, 37.5001], f"경로 {L['2호선']['p']}")
check(L["2호선"]["c"] == "#00A23F", "색")

# 병원(OSM): 요양·치과는 빼고, 대학·종합병원·응급실만, 같은 병원 두 번은 하나로
H = poi.osm_hospital_rows([
    {"type": "node", "id": 1, "lon": 127.0857, "lat": 37.4882, "tags": {"amenity": "hospital", "name": "삼성서울병원", "emergency": "yes"}},
    {"type": "way", "id": 2, "center": {"lon": 127.0859, "lat": 37.4884}, "tags": {"amenity": "hospital", "name": "삼성서울병원"}},
    {"type": "node", "id": 3, "lon": 127.0, "lat": 37.5, "tags": {"amenity": "hospital", "name": "행복요양병원"}},
    {"type": "node", "id": 4, "lon": 127.01, "lat": 37.5, "tags": {"amenity": "hospital", "name": "강남치과병원"}},
    {"type": "node", "id": 5, "lon": 127.02, "lat": 37.5, "tags": {"amenity": "hospital", "name": "서울의료원"}},
    {"type": "node", "id": 6, "lon": 127.03, "lat": 37.5, "tags": {"amenity": "hospital", "name": "튼튼정형외과병원"}},
    {"type": "node", "id": 7, "lon": 125.75, "lat": 39.03, "tags": {"amenity": "hospital", "name": "평양종합병원"}},
])
check([(x[1], x[4]) for x in H] == [("삼성서울병원", "응급실 있음"), ("서울의료원", "병원")], f"병원 OSM {H}")

print("시험 통과")
