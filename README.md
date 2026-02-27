# S14P21B209

## Git Convention

### Branch 전략
- main: 배포/최종 안정 브랜치 (직접 작업 금지)
- prestudy: 사전 과제/개인 학습용 (main과 무관)
- feature/*: 기능 개발
- fix/*: 버그 수정
- docs/*: 문서 변경
- refactor/*: 리팩토링

### Commit 메시지 규칙 (Conventional Commits)
- feat: 기능 추가
- fix: 버그 수정
- docs: 문서 변경
- refactor: 리팩토링 (기능 변화 없음)
- test: 테스트 코드
- chore: 빌드/설정/잡일

예)
- feat: add login API
- fix: handle null pointer in auth
- docs: update git convention

### PR 규칙
- main에는 PR로만 머지
- PR 템플릿(권장):
  - 작업 내용:
  - 테스트 방법:
  - 관련 이슈:
