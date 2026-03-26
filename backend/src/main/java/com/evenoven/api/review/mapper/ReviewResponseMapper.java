package com.evenoven.api.review.mapper;

import com.evenoven.api.review.dto.request.PurchaseRequest;
import com.evenoven.api.review.dto.response.ReviewResponse;
import com.evenoven.api.review.entity.Review;
import com.evenoven.api.review.entity.ReviewImage;
import com.evenoven.api.review.repository.ReviewImageRepository;
import com.evenoven.api.review.repository.ReviewPurchaseRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.util.List;

@Component
@RequiredArgsConstructor
public class ReviewResponseMapper {

    private final ReviewImageRepository reviewImageRepository;
    private final ReviewPurchaseRepository reviewPurchaseRepository;

    public ReviewResponse toResponse(Review review) {

        List<PurchaseRequest> purchases = reviewPurchaseRepository.findByReviewId(review.getId()).stream()
                .map(purchase -> new PurchaseRequest(
                        purchase.getName(),
                        purchase.getPrice()
                ))
                .toList();

        List<String> imageUrls = reviewImageRepository.findByReviewIdOrderByDisplayOrderAsc(review.getId()).stream()
                .map(ReviewImage::getImageUrl)
                .toList();

        Long userId = review.getUser() != null ? review.getUser().getId() : null;
        String userNickname = review.getUser() != null ? review.getUser().getNickname() : "알 수 없음";

        return new ReviewResponse(
                review.getId(),
                review.getBakery().getId(),
                review.getBakery().getName(),
                userId,
                userNickname,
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
}
