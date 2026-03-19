package com.evenoven.api.user.service;

import com.evenoven.api.global.error.ErrorCode;
import com.evenoven.api.global.exception.CustomException;
import com.evenoven.api.review.dto.response.ReviewPageResponse;
import com.evenoven.api.review.dto.response.ReviewResponse;
import com.evenoven.api.review.entity.Review;
import com.evenoven.api.review.mapper.ReviewResponseMapper;
import com.evenoven.api.review.repository.ReviewRepository;
import com.evenoven.api.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;

import java.util.List;

@Service
@RequiredArgsConstructor
public class UserService {

    private final UserRepository userRepository;
    private final ReviewRepository reviewRepository;
    private final ReviewResponseMapper reviewResponseMapper;

    public ReviewPageResponse getMyReviews(Long userId, int page, int size) {
        if (page < 0 || size <= 0) {
            throw new CustomException(ErrorCode.COMMON_BAD_REQUEST);
        }

        userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));

        Page<Review> reviewPage = reviewRepository.findByUserIdOrderByCreatedAtDesc(
            userId,
            PageRequest.of(page, size)
        );

        List<ReviewResponse> content = reviewPage.getContent().stream()
                .map(reviewResponseMapper::toResponse)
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
}
