package com.evenoven.api.review.repository;

import com.evenoven.api.review.entity.Review;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.UUID;

public interface ReviewRepository extends JpaRepository<Review, Long> {
    // 빵집별 리뷰 목록 조회
    Page<Review> findByBakeryId(UUID bakeryId, Pageable pageable);
    // 빵집 리뷰 목록 최신순 조회
    Page<Review> findByBakeryIdOrderByCreatedAtDesc(UUID bakeryId, Pageable pageable);
    // 내 빵집 리뷰 목록 최신순 조회
    Page<Review> findByUserIdOrderByCreatedAtDesc(Long userId, Pageable pageable);
}
