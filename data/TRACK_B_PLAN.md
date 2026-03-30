# Track B 작업 계획서 (Official API Seed Builder)

## 1. 목적
- Track B는 **공식 API 기반 시드/보강 데이터 생성 파이프라인**이다.
- Track A(크롤러)와 분리 운영한다.
- 산출물은 Track A가 즉시 사용할 수 있는 `data/seed/seed_places.jsonl` 및 보강 파일이다.

## 2. 범위
### 2.1 In Scope (우선순위)
1. Public Data Portal (식품위생 인허가/제과점 관련)
2. Small Business API
3. Kakao Local API (좌표/후보 확장)
4. Naver Search API (후보 확장)
5. Google Places API (좌표/정규화 보강)
6. TourAPI (관광 상권 보강)
7. Naver DataLab / Google Trends (트렌드 시계열)
8. YouTube API (영상 신호)

### 2.2 Out of Scope
- Track A 크롤링 로직 변경
- 추천 모델/랭킹 모델 본학습
- 실시간 스트리밍 처리

## 3. 핵심 산출물
1. `data/seed/seed_places.jsonl` (Track A 입력용, 필수)
2. `data/enrich/place_candidates.jsonl`
3. `data/enrich/place_trends.jsonl`
4. `data/enrich/place_videos.jsonl`
5. `data/state/trackb_{pipeline}.json`
6. `data/logs/trackb/{pipeline}/dt=YYYYMMDD.log`

## 4. Track A 연동 계약 (고정)
Track B 결과 시드는 아래 최소 필드를 충족해야 한다.
- `name` (string)
- `district` (string)
- `road_address` (string)
- `jibun_address` (optional)
- `lat/lng` (float, `latitude/longitude` 있으면 normalize)

권장 추가 필드:
- `category`, `phone`, `raw`, `source_keys`, `confidence`

## 5. 데이터 품질 정책
1. 중복 제거 키
- 1차: `name + road_address + district`
- 2차: 좌표 근접(반경 30m) + 유사 상호

2. 좌표 품질
- 위경도 범위 검증
- 정밀도 낮은 좌표는 보강 API(카카오/구글)로 재조회

3. 상태 필터
- 폐업/휴업 제외 기본값
- 원본 상태는 `raw`에 보존

4. 프랜차이즈 필터
- Track B 단계에서 동일 정책 적용
- 화이트리스트 예외 허용

## 6. 시스템 설계
### 6.1 실행 방식
- Docker 단독 실행 (로컬 의존성 없음)
- 배치형 파이프라인
- 재시작 가능(checkpoint)

### 6.2 모듈 구조(제안)
- `trackb/config.py`: 환경변수/설정 로더
- `trackb/clients/*.py`: API 클라이언트
- `trackb/pipelines/*.py`: 소스별 수집 파이프
- `trackb/normalize.py`: 공통 정규화
- `trackb/dedupe.py`: 중복 제거
- `trackb/checkpoint.py`: 상태 저장
- `trackb/writer.py`: jsonl writer
- `trackb/job.py`: 엔트리포인트

### 6.3 실행 인터페이스(제안)
- `JOB=trackb_seed`
- `TRACKB_PIPELINE=public_data|smallbiz|kakao|naver|google|tour|trend|youtube|merge`
- `PART=-1|0..5`
- `MAX_ITEMS` (테스트용)

## 7. 단계별 구현 계획
### Phase 0 (1~2일): 골격/공통기반
- Track B 엔트리포인트 추가
- 체크포인트/로그/JSONL writer 공통화
- Docker env 변수 정리

### Phase 1 (2~3일): Public Data Portal 파이프라인
- 기존 seed updater 로직 Track B 구조로 리팩터
- CSV/JSON/XML 수용
- PART 필터/프랜차이즈 필터 적용

### Phase 2 (2~3일): Small Business + Kakao Local
- 상호/주소 기반 후보 확장
- 좌표/카테고리 보강
- confidence 점수 부여

### Phase 3 (2~3일): Naver Search + Google Places + TourAPI
- 보강 필드 병합 규칙 확정
- 충돌 시 source priority 적용

### Phase 4 (2일): Trend/Video 신호
- DataLab/GoogleTrends -> `place_trends.jsonl`
- YouTube -> `place_videos.jsonl`

### Phase 5 (2일): Merge/출력 안정화
- 소스 통합/중복 제거/품질 스코어
- 최종 `seed_places.jsonl` 생성
- 리포트(`stats.json`) 생성

### Phase 6 (1~2일): 운영 준비
- 스모크 테스트
- 실패 재시도/백오프
- 운영 runbook 작성

## 8. 병합 우선순위 규칙(초안)
- 주소: Public Data > Kakao > Google > Naver
- 좌표: Kakao > Google > Public Data > Naver
- 카테고리: Public Data > SmallBiz > Google > Kakao > Naver
- 전화번호: Public Data > Kakao > Google > Naver

## 9. 상태/재시작 전략
- 파일: `data/state/trackb_{pipeline}_part{PART}.json`
- 필수 필드:
  - `cursor`
  - `updated_at`
  - `pipeline`
  - `part`
- 주기적 flush (N건 또는 M분)

## 10. 테스트 계획
1. 단위 테스트
- API 응답 파싱
- 정규화/좌표 변환
- 중복 제거
- 병합 우선순위

2. 통합 테스트
- mock API 서버 기반 pipeline run
- checkpoint resume 검증
- seed 스키마 검증

3. 스모크 테스트
- `MAX_ITEMS=20`
- PART 5 기준 end-to-end

## 11. 보안/운영
- API 키는 env + `keys/` 마운트로 주입
- 키 파일 git ignore 유지
- 에러 로그에 민감정보 마스킹

## 12. GCP 적재 계획
1. Raw 보강 파일 -> GCS
- `gs://evenoven-storage/raw_data/trackb/...`

2. 선택: BigQuery 적재
- dataset: `bakery_raw`
- table naming: `trackb_{pipeline}_{file_stem}`

3. 권한
- Storage Object write 권한
- 재실행 overwrite 시 delete 권한 필요

## 13. 완료 기준 (DoD)
1. `trackb_seed` 실행으로 `data/seed/seed_places.jsonl` 생성
2. PART 0~5 필터 동작
3. checkpoint resume 동작
4. 테스트 통과
- unit/integration/smoke
5. Track A에서 생성 시드로 즉시 수집 가능

## 14. 리스크 및 대응
1. API 쿼터 초과
- 캐시/재시도/백오프/일별 분산 실행
2. 소스 간 값 충돌
- 우선순위 표 + raw 보존
3. 좌표 품질 편차
- 다중 소스 교차검증 + confidence
4. 정책 변경
- 브랜드/필터 룰 파일화

## 15. 실행 예시 (완성 후)
```powershell
# 1) 빌드
.\run.ps1 build

# 2) Track B 시드 갱신 (예: Public Data)
docker run --rm \
  -e JOB=trackb_seed \
  -e TRACKB_PIPELINE=public_data \
  -e PART=-1 \
  -e PUBLIC_DATA_ENDPOINT="..." \
  -e PUBLIC_DATA_API_KEY="..." \
  -v "${PWD}\data:/app/data" \
  bakery-crawler:latest

# 3) Merge 파이프라인
docker run --rm \
  -e JOB=trackb_seed \
  -e TRACKB_PIPELINE=merge \
  -e PART=-1 \
  -v "${PWD}\data:/app/data" \
  bakery-crawler:latest
```
