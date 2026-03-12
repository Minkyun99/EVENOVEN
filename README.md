
# S14P21B209

## Git Convention

> ✅ 모든 개발은 `develop`에서 시작합니다.  
> 🚫 `main` / `develop` 브랜치 직접 push 금지 (MR 사용)

---

## 1) Branch Strategy

### 브랜치 역할

- `main`
  - 배포(Production) 브랜치
  - 항상 안정 상태 유지

- `develop`
  - 통합 개발 브랜치
  - 모든 feature 브랜치는 여기로 merge

- `feature/*`, `fix/*`, `refactor/*`, `docs/*`, `chore/*`
  - 실제 작업 브랜치
  - 반드시 `develop`에서 분기

---

### 브랜치 네이밍 규칙

형식:

- `{type}/{team}/short-description`

#### type
- `feature` : 기능 개발
- `fix` : 버그 수정
- `refactor` : 리팩토링
- `docs` : 문서 작업
- `chore` : 설정 / 인프라 / CI 등

#### team
- `frontend`
- `backend`
- `infra`
- `data`
- `ai`

#### 예시

- `feature/backend/login-api`  
- `feature/frontend/search-ui`  
- `feature/backend/deploy`  
- `fix/backend/auth-error`  
- `chore/infra/gitlab-ci`  
- `docs/backend/api-readme`


---

## 2) Workflow (개발 흐름)

### 1️⃣ develop 최신화

```bash
git checkout develop
git pull
````

### 2️⃣ 작업 브랜치 생성

```bash
git checkout -b feature/backend/login-api
```

### 3️⃣ 작업 후 commit & push

```bash
git add .
git commit -m "feat(backend): add login API"
git push -u origin feature/backend/login-api
```

### 4️⃣ Merge Request 생성

```
feature/* → develop
```

**develop에 직접 push 금지!!!!!!!!!**

### 5️⃣ 릴리즈 시

```
develop → main
```

---

## 3) Commit Message Convention

형식:

- `type(scope): summary`

### type

* `feat` : 기능 추가
* `fix` : 버그 수정
* `refactor` : 리팩토링
* `docs` : 문서 변경
* `test` : 테스트 코드
* `chore` : 설정/빌드/의존성/인프라 작업

### scope (팀 영역)

* `frontend`
* `backend`
* `infra`
* `data`
* `ai`

---

### ✅ 좋은 예시


- `feat(backend): 데이터소스 타임존 업로드`  
- `feat(frontend): 검색 UI 구현`  
- `fix(ai): ai 챗봇 응답 형태 수정`  
- `chore(infra): 깃랩 ci 파이프라인 수정`  
- `docs(data): 크롤러 코드 사용법 수정`  


### ❌ 나쁜 예시

```
- update
- fix bug
- final commit
```

---

## 4) Merge Request Rules

* `main`, `develop` 직접 push 금지
* 기능 단위 MR 생성
* **Squash Merge 사용 권장**

  * 여러 커밋을 하나로 합쳐 히스토리 정리

MR 제목 예시:

```
feat(frontend): 검색 UI 구현
```

---

## 5) Environment Rules

* `.env` 파일 커밋 금지
* `.env.example`만 공유
* 비밀 키/토큰 Git 업로드 금지
