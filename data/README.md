# Bakery Crawler (Track A)

## Run
```bash
docker build -t bakery-crawler:latest .
docker run --rm \
  -e SOURCE=naver_place \
  -e PART=5 \
  -e MODE=review \
  -e MAX_ITEMS=200 \
  -v $(pwd)/data:/app/data \
  bakery-crawler:latest
```

## Quick Run (Windows PowerShell)
Long docker commands are wrapped by `run.ps1` and `run-all.ps1`.

```powershell
.\run.ps1 build
.\run.ps1 seed-update
.\run.ps1 crawl -Source naver_place -Part 5 -Mode review -Upload
.\run-all.ps1 -Part 5 -MaxItems 200 -Upload
```

Defaults for `-Upload`:
- `ProjectId=evenoven`
- `Bucket=evenoven-storage`
- `GcsPrefix=raw_data`
- `KeyFile=keys/evenoven-sa.json`

If rerunning the same `source/part/dt/file` path, bucket permission must include overwrite rights
(e.g. `storage.objects.delete`) or use a new prefix (example: `-GcsPrefix raw_data_20260304`).

## Data storage (local)
- raw jsonl: `data/raw/{source}/part={PART}/dt=YYYYMMDD/*.jsonl`
- checkpoint: `data/state/{source}_part{PART}.json`
- logs: `data/logs/{source}/part={PART}/dt=YYYYMMDD.log`

## Required seed file
- `data/seed/seed_places.jsonl`
- each line is a JSON object with fields:
  - `name`, `district`, `road_address`
  - `jibun_address` (optional)
  - `latitude/longitude` or `lat/lng`

## Route strategy (multi-path)
Each seed is processed with expanded route candidates:
1. `seed_url` + raw URL fields (`url/place_url/source_url/homepage/...`)
2. query variants (`district+name+road`, `name+district`, `name`, `name+category`, keyword variants)
3. source-native multi-search URLs (primary + source-specific extras)
4. portal search fanout (`Naver/Daum/Google` + `site:{domain}` and domain aliases)
5. redirect URL recovery (search engine redirect links to target source URL)

`search_result.jsonl` stores all attempted routes and candidate URLs per seed.

## Supported sources and modes
- `naver_place`: `place`, `review`, `search_result`
- `kakao_map`: `place`, `review`, `search_result`
- `diningcode`: `place`, `review`, `menu`, `search_result`
- `mangoplate`: `place`, `review`, `menu`, `search_result`
- `siksin`: `place`, `review`, `menu`, `search_result`
- `catchtable`: `place`, `waiting_snapshot`, `search_result`
- `tabling`: `place`, `waiting_snapshot`, `search_result`
- `baemin`: `place`, `menu`, `review`, `search_result`
- `yogiyo`: `place`, `menu`, `review`, `search_result`
- `coupang_eats`: `place`, `menu`, `review`, `search_result`
- `naver_cafe`: `post`, `comment`, `search_result`
- `dcinside`: `post`
- `clien`: `post`, `comment`, `search_result`
- `ruliweb`: `post`, `comment`, `search_result`
- `instagram`: `post`, `video`, `search_result`
- `x`: `post`, `video`, `search_result`, `trend_series`
- `tiktok`: `video`, `search_result`, `trend_series`

## GCP ingest setup (GCS + BigQuery)
1. Create a GCS bucket and BigQuery dataset.
2. Create a Service Account with roles:
   - `Storage Object Admin` (or narrower upload role)
   - `BigQuery Data Editor`
   - `BigQuery Job User`
3. Download key json and mount it into the container.

Example:
```bash
docker run --rm \
  -e SOURCE=naver_place \
  -e PART=0 \
  -e MODE=place \
  -e GCP_UPLOAD=1 \
  -e GCP_PROJECT_ID=my-gcp-project \
  -e GCP_GCS_BUCKET=my-bakery-raw \
  -e GCP_BQ_DATASET=bakery_raw \
  -e GCP_LOCATION=US \
  -e GOOGLE_APPLICATION_CREDENTIALS=/app/keys/gcp-sa.json \
  -v $(pwd)/data:/app/data \
  -v $(pwd)/keys:/app/keys:ro \
  bakery-crawler:latest
```

When `GCP_UPLOAD=1`, run output files for that execution date are uploaded to:
- `gs://{bucket}/{prefix}/raw/{source}/part={PART}/dt=YYYYMMDD/*.jsonl`

If `GCP_BQ_DATASET` is set, each jsonl is appended to BigQuery:
- table pattern: `{table_prefix}_{source}_{file_stem}` (sanitized)
- defaults: `prefix=bakery-crawler`, `table_prefix=raw`

Optional env vars:
- `GCP_GCS_PREFIX` (default: `bakery-crawler`)
- `GCP_BQ_TABLE_PREFIX` (default: `raw`)



## Seed update from Public Data Portal API
Use `JOB=seed_update` to refresh `data/seed/seed_places.jsonl` before crawling.

Two source modes are supported:
- `PUBLIC_DATA_SOURCE=api` (OpenAPI JSON/XML; requires service key)
- `PUBLIC_DATA_SOURCE=file` (file download URL; key not required)
- `PUBLIC_DATA_SOURCE=auto` (default, chooses by URL)

For API mode:
- `PUBLIC_DATA_ENDPOINT`: Open API endpoint URL
- `PUBLIC_DATA_API_KEY` (or `PUBLIC_DATA_SERVICE_KEY`): service key

For file mode:
- `PUBLIC_DATA_FILE_URL` (or `PUBLIC_DATA_ENDPOINT`): file page/download URL
Example file URL: `https://file.localdata.go.kr/file/bakeries/info`

Optional env vars:
- `PART=-1|0..5` (`-1` = all regions, `0..5` = region-filtered seeds)
- `PUBLIC_DATA_PAGE_SIZE` (default: `200`, API mode)
- `PUBLIC_DATA_MAX_PAGES` (default: `100`, API mode)
- `PUBLIC_DATA_TIMEOUT_SEC` (default: `20`)
- `PUBLIC_DATA_RESPONSE_FORMAT` (`auto|json|xml`, API mode, default: `auto`)
- `PUBLIC_DATA_KEYWORDS` (default: `제과,베이커리,빵,디저트`)
- `PUBLIC_DATA_INCLUDE_CLOSED` (`0|1`, default: `0`)
- `PUBLIC_DATA_BACKUP` (`0|1`, default: `1`)

Franchise filtering (enabled by default):
- `FRANCHISE_FILTER_ENABLED` (`0|1`, default: `1`)
- `FRANCHISE_BRANDS_PATH` (default: `data/reference/ftc_franchise_brands.txt`)
- `FRANCHISE_WHITELIST_PATH` (default: `data/reference/franchise_whitelist.txt`)
- `FRANCHISE_BRANDS` (comma-separated inline brand list)
- `FRANCHISE_WHITELIST` (comma-separated inline whitelist, e.g. `성심당,태극당,BnC`)

Example (file mode):
```bash
docker run --rm \
  -e JOB=seed_update \
  -e PUBLIC_DATA_SOURCE=file \
  -e PART=-1 \
  -e PUBLIC_DATA_FILE_URL="https://file.localdata.go.kr/file/bakeries/info" \
  -v $(pwd)/data:/app/data \
  bakery-crawler:latest
```

Example (API mode):
```bash
docker run --rm \
  -e JOB=seed_update \
  -e PUBLIC_DATA_SOURCE=api \
  -e PART=-1 \
  -e PUBLIC_DATA_ENDPOINT="https://apis.data.go.kr/...." \
  -e PUBLIC_DATA_API_KEY="your-service-key" \
  -e PUBLIC_DATA_MAX_PAGES=20 \
  -v $(pwd)/data:/app/data \
  bakery-crawler:latest
```

The updater writes:
- `data/seed/seed_places.jsonl` (new seed)
- `data/seed/seed_places.backup_YYYYMMDDHHMMSS.jsonl` (if backup enabled and previous file exists)





Resume behavior:
- `MAX_ITEMS` limits each run only.
- Next run resumes from saved cursor for the same `source + part + mode`.
- State file keeps `mode_cursors`, so each mode (`place/review/post/...`) resumes independently.

