package com.evenoven.api.review.repository;

import com.evenoven.api.review.entity.Review;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.UUID;

public interface ReviewRepository extends JpaRepository<Review, Long> {

    // 빵집 리뷰 목록 최신순 조회 (활성화된 리뷰만)
    Page<Review> findByBakeryIdAndIsActiveTrueOrderByCreatedAtDesc(UUID bakeryId, Pageable pageable);

    // 내 리뷰 목록 최신순 조회
    Page<Review> findByUserIdOrderByCreatedAtDesc(Long userId, Pageable pageable);

    // 회원 탈퇴 시 해당 유저의 모든 리뷰 비활성화 (is_active = false, user_id = null)
    @Modifying
    @Query("UPDATE Review r SET r.isActive = false, r.user = null WHERE r.user.id = :userId")
    void deactivateAllByUserId(@Param("userId") Long userId);

    // 회원 탈퇴 여부 확인용 (특정 유저의 활성 리뷰 목록)
    List<Review> findAllByUserId(Long userId);
}
