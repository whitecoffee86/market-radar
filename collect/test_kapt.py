"""kapt.py 시험 — 네트워크 없이 주소 읽기·기본 정보 읽기·실거래 단지와 잇기"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kapt  # noqa: E402


def check(c, msg):
    if not c:
        raise SystemExit("실패: " + msg)


check(kapt.addr_key("서울특별시 서초구 서초동 1671-5 대림서초리시온", "서초동") == ("서초동", "1671-5"), "지번 주소")
check(kapt.addr_key("경기도 화성시 봉담읍 동화리 234 봉담자이", "동화리") == ("동화리", "234"), "읍 리 주소")
check(kapt.addr_key("", "서초동") is None, "빈 주소")
b = kapt.parse_bass({"kaptdaCnt": "1,230", "kaptDongCnt": "15", "kaptUsedate": "20091130", "kaptBcompany": "(주)GS건설", "codeHeatNm": "지역난방", "kaptAddr": "주소"})
check(b[:6] == [1230, 15, "20091130", "GS건설", "지역난방", "주소"], f"기본 정보 {b}")
check(kapt.items_of({"item": {"kaptCode": "A1"}}) == [{"kaptCode": "A1"}], "item 하나")
check(kapt.items_of({"items": [{"kaptCode": "A1"}, {"kaptCode": "A2"}]})[1]["kaptCode"] == "A2", "items 목록")

apts = [{"id": "11650-605", "n": "대림서초리시온", "u": "서초동", "j": "1671-5", "y": 2003},
        {"id": "11650-1", "n": "래미안퍼스티지", "u": "반포동", "j": "20-43", "y": 2009},
        {"id": "11650-2", "n": "반포자이", "u": "반포동", "j": "20-0", "y": 2008},
        {"id": "11650-3", "n": "없는단지", "u": "잠원동", "j": "1", "y": 1990}]
cands = [("A1", "대림서초리시온", "서초동", "1671-5", 2003), ("A2", "래미안 퍼스티지 아파트", "반포동", "19", 2009),
         ("A3", "반포자이", "반포동", "20", 2008), ("A4", "잠원한신", "잠원동", "50", 1985)]
m = kapt.match(apts, cands)
check(m == {"11650-605": "A1", "11650-2": "A3", "11650-1": "A2"}, f"잇기 {m}")
print("시험 통과")
