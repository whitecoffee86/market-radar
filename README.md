# market-radar · 부동산 시장 통합 화면

전국 지도에서 시장 흐름과 규제지역을 보고, 지역을 누르면 그 지역의 지표와 단지 실거래, 청약 결과를 한 화면에서 보는 웹 화면입니다.

- 화면 주소: https://whitecoffee86.github.io/market-radar/
- 공공데이터만 사용합니다. 회사 내부 자료(사업지, 적정분양가, 분양률)는 이 저장소에 올리지 않습니다.
- 민간 플랫폼(네이버 부동산, 호갱노노, 아실)의 매물·호가는 가져오지 않습니다.

## 지금 상태

| 항목 | 상태 |
|---|---|
| 지도 화면(전국·시군구, 규제지역 레이어) | 올라가 있음. 시장 숫자와 단지는 예시, 규제지역은 실제 지정 현황 |
| 청약홈 분양정보·경쟁률 수집 | 매일 05:17 실제 데이터 수집 중 |
| 10대 건설사 청약 성적표 화면 | 실제 데이터로 연결됨 |
| 국토부 실거래 수집 | 다음 단계 |

## 처음 한 번 해야 하는 것

1. **공공데이터포털(data.go.kr) 활용신청** – 아래 두 서비스 (신청하면 바로 승인됩니다)
   - 한국부동산원_청약홈 분양정보 조회 서비스
   - 한국부동산원_청약홈 청약접수 경쟁률 및 특별공급 신청현황 조회 서비스
2. **키 등록** – 이 저장소 Settings → Secrets and variables → Actions → New repository secret
   - Name: `DATA_GO_KR_KEY`
   - Secret: 공공데이터포털 마이페이지의 일반 인증키 (Encoding, Decoding 어느 쪽이든 됩니다)
3. **화면 주소 켜기** – Settings → Pages → Build and deployment → Source 를 **GitHub Actions** 로
4. **첫 수집 실행** – Actions → "매일 수집" → Run workflow

키는 코드나 대화에 적지 않습니다. Secrets 에 넣은 값은 다시 볼 수 없고, 실행 기록에도 가려집니다.

## 매일 돌아가는 방식

```
매일 05:17 (한국 시간)  GitHub Actions
  ├─ collect/test_cheongyak.py   가짜 응답으로 계산이 맞는지 먼저 시험
  ├─ collect/cheongyak.py        청약홈 API → data/cheongyak.json, data/cheongyak_full.json
  ├─ 바뀐 데이터만 저장소에 저장
  └─ 화면 다시 배포
```

- 모집공고일 2024-01-01 이후의 APT 분양 공고를 받습니다. 더 과거가 필요하면 Run workflow 의 `since` 에 날짜를 넣습니다.
- 받을 단지가 40곳을 넘으면 단지별로 묻지 않고 표 전체를 받습니다(약 120회 호출, 2분).
- 경쟁률은 접수가 끝나고 45일 동안 매일 다시 받습니다(청약홈 수치가 나중에 바뀌는 경우가 있음).
- Run workflow 에서 `probe` 를 켜면 수집하지 않고 API가 어떻게 답하는지만 확인합니다.

## 집계 기준

- 성적표는 **민영 아파트의 처음 분양**만 셉니다. 조합원 취소분, 보류지, 회차 물량, 잔여세대 공고(`minor: true`)와 공공분양·신혼희망타운은 뺍니다.
- 1순위 경쟁률 "합계 기준" = 1순위 접수 합계 ÷ 일반공급 세대수 합계. "단지 중앙값" = 단지별 1순위 경쟁률의 중앙값. 인기 단지 몇 곳이 합계를 끌어올리므로 둘을 같이 봅니다.
- 재공고는 무순위·임의공급 공고만 셉니다. 불법행위 재공급은 미계약과 무관해 세지 않습니다.

## 10대 건설사와 컨소 규칙

- 기준: 2026년 시공능력평가 순위 (삼성물산, 현대건설, GS건설, 현대엔지니어링, 대우건설, DL이앤씨, 롯데건설, 포스코이앤씨, SK에코플랜트, IPARK현대산업개발). 매년 7월 말 발표 뒤 `collect/builders.py` 의 `TOP10` 을 고칩니다.
- 시공사 표기에 10대 건설사가 한 곳이라도 있으면 그 회사 실적으로 잡습니다.
- 두 곳 이상이면 각 회사에 모두 잡고 `consortium: true` 로 표시합니다. 10대 전체 합계에서는 단지를 한 번만 셉니다.
- 자이S&D, DL건설 같은 계열사는 10대 건설사로 잡지 않습니다.

## data/cheongyak.json (화면용) · data/cheongyak_full.json (전체)

```
updated     내용이 마지막으로 바뀐 시각
builders[]  10대 건설사별 요약
apt[]       단지별
  id, name, minor, sido, units, notice(모집공고일), rcept[접수 시작, 끝], movein(입주 예정월)
  kind(민영/국민), builder(시공사 표기), top10[], consortium, capped(분양가상한제), redev(정비사업)
  types[]   주택형별 공급 세대수와 분양 최고가(만원)
  sum       일반공급 세대수, 1·2순위 접수, 1순위 경쟁률, 미달 주택형 수, 면적대별 합계, 84㎡ 분양가, 최저 가점
  status    ok / pending(접수 전·진행) / empty(민영인데 경쟁률 비어 있음) / na(청약홈 접수가 아닌 공공분양) / todo(아직 못 받음)
  re[]      이 단지의 무순위·임의공급·불법행위 재공급 공고
전체 파일에만: cmpet[] 주택형·순위·거주지역별 접수, score[] 당첨 가점, special[] 특별공급, renotice[] 재공고 전체
```

재공고는 단지 이름으로 원래 공고와 잇습니다. 이름이 다르게 적혔거나 2024년 이전에 분양한 단지의 공고는 이어지지 않습니다.

## 폴더

```
index.html, geo.json        화면 (지도 경계: 통계청 2018)
data/                       수집 결과. Actions 가 갱신
collect/cheongyak.py        청약홈 수집
collect/builders.py         시공사 이름 정리, 10대 건설사 분류
collect/test_cheongyak.py   수집 코드 시험 (python collect/test_cheongyak.py)
collect/probe.py            API가 어떻게 답하는지 확인
.github/workflows/          매일 수집, 화면 배포
```

## 자료 출처

한국부동산원 청약홈(공공데이터포털), 통계청 행정구역 경계. 접수 건수는 청약홈 최종 수치와 다를 수 있습니다.
