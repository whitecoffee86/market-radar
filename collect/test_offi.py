"""offi.py 시험 — 네트워크 없이 응답 읽기와 건물별 묶기"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import offi  # noqa: E402


def check(c, msg):
    if not c:
        raise SystemExit("실패: " + msg)


it = {"buildYear": "2024", "cdealType": "", "dealAmount": "115,000", "dealDay": "14", "dealMonth": "12", "dealYear": "2026",
      "excluUseAr": "43.1607", "floor": "19", "jibun": "653-4", "offiNm": "원에디션 강남", "umdNm": "논현동"}
p = offi.parse(it, "202612")
check(p == ["원에디션 강남", "논현동", "653-4", 20261214, 43.16, 19, 115000, 2024, 0], f"응답 읽기 {p}")
check(offi.parse({**it, "dealAmount": "0"}, "202612") is None, "금액 0 은 뺀다")
check(offi.parse({**it, "cdealType": "O"}, "202612")[8] == 1, "해제 표시")

today = dt.datetime(2026, 12, 21, tzinfo=offi.T.KST) if hasattr(offi.T, "KST") else dt.datetime(2026, 12, 21)
rows = [("11230", "원에디션 강남", "논현동", "653-4", 20261214, 43.16, 19, 115000, 2024, 0),
        ("11230", "원에디션 강남", "논현동", "653-4", 20260310, 43.16, 10, 105000, 2024, 0),
        ("11230", "원에디션 강남", "논현동", "653-4", 20260401, 43.16, 12, 99000, 2024, 1),
        ("11230", "작은오피스텔", "역삼동", "1", 20250101, 20.0, 3, 20000, 2010, 0)]
i = offi.bid("원에디션 강남", "논현동", "653-4")
out = offi.build(rows, today, {"11230|" + i: [127.03, 37.51]})
A = out["11230"]["apts"]
check(A[0][0] == i and A[0][5:7] == [127.03, 37.51], f"좌표 {A[0]}")
check(A[0][7] == 2 and A[0][8] == 20261214 and A[0][9] == 115000, f"1년 거래·마지막 {A[0]}")
check(A[0][11] == round(sorted([115000 / (43.16 / 3.3058), 105000 / (43.16 / 3.3058)])[0] / 2 + sorted([115000 / (43.16 / 3.3058), 105000 / (43.16 / 3.3058)])[1] / 2), f"3.3㎡당 {A[0][11]}")
check(A[1][7] == 0 and A[1][5] == 0, f"1년 넘은 건물 {A[1]}")
check(len(out["11230"]["rows"]) == 4 and out["11230"]["rows"][0][:2] == [0, 20261214], "거래 줄")
print("시험 통과")
