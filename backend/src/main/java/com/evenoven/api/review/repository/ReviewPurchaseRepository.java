package com.evenoven.api.review.repository;

import com.evenoven.api.review.entity.ReviewPurchase;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface ReviewPurchaseRepository extends JpaRepository<ReviewPurchase, Long> {
    List<ReviewPurchase> findByReviewId(Long reviewId);
}
