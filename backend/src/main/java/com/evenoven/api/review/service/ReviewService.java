package com.evenoven.api.review.service;

import com.evenoven.api.bakery.entity.Bakery;
import com.evenoven.api.bakery.entity.BakeryRating;
import com.evenoven.api.bakery.repository.BakeryRatingRepository;
import com.evenoven.api.bakery.repository.BakeryRepository;
import com.evenoven.api.global.error.ErrorCode;
import com.evenoven.api.global.exception.CustomException;
import com.evenoven.api.review.dto.request.PurchaseRequest;
import com.evenoven.api.review.dto.request.ReviewRequest;
import com.evenoven.api.review.dto.response.ReviewPageResponse;
import com.evenoven.api.review.dto.response.ReviewResponse;
import com.evenoven.api.review.entity.Review;
import com.evenoven.api.review.entity.ReviewImage;
import com.evenoven.api.review.entity.ReviewPurchase;
import com.evenoven.api.review.repository.ReviewImageRepository;
import com.evenoven.api.review.repository.ReviewPurchaseRepository;
import com.evenoven.api.review.repository.ReviewRepository;
import com.evenoven.api.user.entity.User;
import com.evenoven.api.user.repository.UserRepository;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.util.List;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class ReviewService {

    private final ReviewRepository reviewRepository;
    private final ReviewImageRepository reviewImageRepository;
    private final ReviewPurchaseRepository reviewPurchaseRepository;
    private final BakeryRepository bakeryRepository;
    private final BakeryRatingRepository bakeryRatingRepository;
    private final UserRepository userRepository;

    @Transactional
    public ReviewResponse createReview(UUID bakeryId, Long userId, @Valid ReviewRequest request) {
        validateCreateRequest(request);

        Bakery bakery = bakeryRepository.findById(bakeryId)
                .orElseThrow(() -> new CustomException(ErrorCode.BAKERY_NOT_FOUND));

        User user = userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));

        Review review = reviewRepository.save(
                Review.create(
                        bakery,
                        user,
                        request.rating(),
                        request.content(),
                        request.visitDate(),
                        request.waitingTime()
                )
        );

        handleRatingOnCreate(bakeryId, request.rating());

        saveImages(review, request.imageUrls());
        savePurchases(review, request.purchases());

        return toResponse(review);
    }

    private void validateCreateRequest(@Valid ReviewRequest request) {
        if (request.rating() < 0 || request.rating() > 5) {
            throw new CustomException(ErrorCode.REVIEW_INVALID_RATING);
        }

        if (request.content() != null && request.content().length() > 500) {
            throw new CustomException(ErrorCode.REVIEW_CONTENT_TOO_LONG);
        }

        if (request.visitDate() != null && request.visitDate().isAfter(LocalDate.now())) {
            throw new CustomException(ErrorCode.REVIEW_INVALID_VISIT_DATE);
        }

        if (request.imageUrls() != null && request.imageUrls().size() > 5) {
            throw new CustomException(ErrorCode.REVIEW_IMAGE_LIMIT_EXCEEDED);
        }
    }

    private void saveImages(Review review, List<String> imageUrls) {
        if (imageUrls == null || imageUrls.isEmpty()) {
            return;
        }

        for (int i = 0; i < imageUrls.size(); i++) {
            reviewImageRepository.save(
                    ReviewImage.builder()
                            .review(review)
                            .imageUrl(imageUrls.get(i))
                            .displayOrder(i)
                            .build()
            );
        }
    }

    private void savePurchases(Review review, List<PurchaseRequest> purchases) {
        if (purchases == null || purchases.isEmpty()) {
            return;
        }

        for (PurchaseRequest purchase : purchases) {
            reviewPurchaseRepository.save(
                    ReviewPurchase.builder()
                            .review(review)
                            .name(purchase.name())
                            .price(purchase.price())
                            .build()
            );
        }
    }

    public ReviewPageResponse getBakeryReviews(UUID bakeryId, int page, int size) {
        if (page < 0 || size <= 0) {
            throw new CustomException(ErrorCode.COMMON_BAD_REQUEST);
        }

        bakeryRepository.findById(bakeryId)
                .orElseThrow(() -> new CustomException(ErrorCode.BAKERY_NOT_FOUND));

        Page<Review> reviewPage = reviewRepository.findByBakeryIdOrderByCreatedAtDesc(
                bakeryId,
                PageRequest.of(page, size)
        );

        List<ReviewResponse> content = reviewPage.getContent().stream()
                .map(this::toResponse)
                .toList();

        return new ReviewPageResponse(
                content,
                page,
                size,
                reviewPage.getTotalElements(),
                reviewPage.getTotalPages(),
                reviewPage.hasNext()
        );
    }

    public ReviewResponse getReviewDetail(Long reviewId) {

        Review review = reviewRepository.findById(reviewId)
                .orElseThrow(() -> new CustomException(ErrorCode.REVIEW_NOT_FOUND));

        return toResponse(review);
    }

    @Transactional
    public ReviewResponse updateReview(Long reviewId, Long userId, ReviewRequest request) {

        Review review = reviewRepository.findById(reviewId)
                .orElseThrow(() -> new CustomException(ErrorCode.REVIEW_NOT_FOUND));

        // 작성자 검증
        if (!review.getUser().getId().equals(userId)) {
            throw new CustomException(ErrorCode.REVIEW_FORBIDDEN);
        }

        validateCreateRequest(request);

        int oldRating = review.getRating();

        review.update(
            request.rating(),
            request.content(),
            request.visitDate(),
            request.waitingTime()
        );

        handleRatingOnUpdate(review.getBakery().getId(), oldRating, request.rating());

        // 기존 이미지 삭제 후 재등록
        reviewImageRepository.deleteAll(reviewImageRepository.findByReviewIdOrderByDisplayOrderAsc(reviewId));
        saveImages(review, request.imageUrls());

        // 기존 구매 삭제 후 재등록
        reviewPurchaseRepository.deleteAll(reviewPurchaseRepository.findByReviewId(reviewId));
        savePurchases(review, request.purchases());

        return toResponse(review);
    }

    @Transactional
    public void deleteReview(Long reviewId, Long userId) {

        Review review = reviewRepository.findById(reviewId)
                .orElseThrow(() -> new CustomException(ErrorCode.REVIEW_NOT_FOUND));

        if (!review.getUser().getId().equals(userId)) {
            throw new CustomException(ErrorCode.REVIEW_FORBIDDEN);
        }

        handleRatingOnDelete(review.getBakery().getId(), review.getRating());

        // 자식 데이터 먼저 삭제
        reviewImageRepository.deleteAll(reviewImageRepository.findByReviewIdOrderByDisplayOrderAsc(reviewId));
        reviewPurchaseRepository.deleteAll(reviewPurchaseRepository.findByReviewId(reviewId));

        reviewRepository.delete(review);
    }

    private ReviewResponse toResponse(Review review) {

        List<PurchaseRequest> purchases = reviewPurchaseRepository.findByReviewId(review.getId()).stream()
                .map(purchase -> new PurchaseRequest(
                        purchase.getName(),
                        purchase.getPrice()
                ))
                .toList();

        List<String> imageUrls = reviewImageRepository.findByReviewIdOrderByDisplayOrderAsc(review.getId()).stream()
                .map(ReviewImage::getImageUrl)
                .toList();

        return new ReviewResponse(
                review.getId(),
                review.getBakery().getId(),
                review.getUser().getId(),
                review.getRating(),
                review.getContent(),
                review.getVisitDate(),
                review.getWaitingTime(),
                purchases,
                imageUrls,
                review.getCreatedAt(),
                review.getUpdatedAt()
        );
    }

    // 리뷰 점수 관련 로직들

    // 리뷰 생성 시
    private void handleRatingOnCreate(UUID bakeryId, int rating) {

        BakeryRating ratingEntity = bakeryRatingRepository.findById(bakeryId)
                .orElseGet(() -> BakeryRating.builder()
                        .bakeryId(bakeryId)
                        .reviewCount(0)
                        .reviewSum(0.0)
                        .userRate(0.0)
                        .build());

        ratingEntity.addReview(rating);

        bakeryRatingRepository.save(ratingEntity);
    }

    // 리뷰 수정 시
    private void handleRatingOnUpdate(UUID bakeryId, int oldRating, int newRating) {

        BakeryRating ratingEntity = bakeryRatingRepository.findById(bakeryId)
                .orElseThrow(() -> new CustomException(ErrorCode.BAKERY_RATING_NOT_FOUND));

        ratingEntity.updateReview(oldRating, newRating);
        bakeryRatingRepository.save(ratingEntity);
    }

    // 리뷰 삭제 시
    private void handleRatingOnDelete(UUID bakeryId, int rating) {

        BakeryRating ratingEntity = bakeryRatingRepository.findById(bakeryId)
                .orElseThrow(() -> new CustomException(ErrorCode.BAKERY_RATING_NOT_FOUND));

        ratingEntity.removeReview(rating);
        bakeryRatingRepository.save(ratingEntity);
    }
}
