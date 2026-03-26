-- reviews 테이블에 is_active 컬럼 추가 (회원 탈퇴 시 리뷰 비활성화용)
ALTER TABLE reviews ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE;

-- reviews.user_id nullable로 변경 (회원 탈퇴 시 user 참조 해제)
ALTER TABLE reviews ALTER COLUMN user_id DROP NOT NULL;
