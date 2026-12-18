"""분양 주소 → 지도 시군구 코드 시험."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from addr_geo import AddrGeo  # noqa: E402

G = AddrGeo(os.path.join(HERE, "..", "geo.json"))
CASES = {
    "경기도 수원시 영통구 원천동 589": "31014",
    "경기도 화성특례시 동탄구 반송동 99번지": "31240",
    "인천광역시 서해구 인천검암역세권 B-1BL": "23080",
    "인천 검단신도시 AB13블록 (인천광역시 서구 원당동)": "23080",
    "전남광주통합특별시 광산구 신가동": "24050",
    "전남광주통합특별시 여수시 웅천동": "36020",
    "광주연구개발특구 첨단3지구 A8블록(전라남도 장성군 진원면)": "36450",
    "김포 한강신도시 Ab-01": "31230",
    "행정중심복합도시 6-3생활권": "29010",
    "서울특별시 서대문구 홍은동 355": "11130",
    "부산광역시 강서구 강동동 에코델타시티 5BL": "21120",
    "경기도 광주시 양벌동 산54-3": "31250",
}
for addr, want in CASES.items():
    got = G(addr)
    assert got == want, (addr, got, want)
assert G("경기도 수원시 영화동 271-7") is None          # 구가 없으면 정하지 않는다
print("분양 주소 시험 통과 ·", len(CASES), "건")
