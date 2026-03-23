package com.evenoven.api.user.service;

import com.evenoven.api.global.error.ErrorCode;
import com.evenoven.api.global.exception.CustomException;
import com.evenoven.api.review.dto.response.ReviewPageResponse;
import com.evenoven.api.review.dto.response.ReviewResponse;
import com.evenoven.api.review.entity.Review;
import com.evenoven.api.review.mapper.ReviewResponseMapper;
import com.evenoven.api.review.repository.ReviewRepository;
import com.evenoven.api.route.dto.response.RouteResponse;
import com.evenoven.api.route.dto.response.RouteSummaryPageResponse;
import com.evenoven.api.route.dto.response.RouteSummaryResponse;
import com.evenoven.api.route.entity.Route;
import com.evenoven.api.route.repository.RouteBakeryRepository;
import com.evenoven.api.route.repository.RouteRepository;
import com.evenoven.api.user.dto.response.UserResponse;
import com.evenoven.api.user.entity.User;
import com.evenoven.api.user.entity.UserStatus;
import com.evenoven.api.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.UUID;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class UserService {

    private final UserRepository userRepository;
    private final ReviewRepository reviewRepository;
    private final ReviewResponseMapper reviewResponseMapper;
    private final RandomNicknameService randomNicknameService;
    private final RouteRepository routeRepository;
    private final RouteBakeryRepository routeBakeryRepository;

    public UserResponse getMyProfile(Long userId) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));
        return toUserResponse(user);
    }

    public UserResponse getUserProfile(Long userId) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));
        if (user.getStatus() == UserStatus.DELETED) {
            throw new CustomException(ErrorCode.USER_DELETED);
        }
        return toUserResponse(user);
    }

    @Transactional
    public void deleteMyAccount(Long userId) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));
        user.changeStatus(UserStatus.DELETED);
    }

    public String generateRandomNickname() {
        return randomNicknameService.generateUniqueNickname();
    }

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

    public RouteSummaryPageResponse getMyRoutes(Long userId, int page, int size) {
        userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));
        return toRouteSummaryPageResponse(userId, page, size);
    }

    public RouteResponse getMyRouteDetail(Long userId, Long routeId) {
        Route route = routeRepository.findById(routeId)
                .orElseThrow(() -> new CustomException(ErrorCode.ROUTE_NOT_FOUND));
        if (!route.getOwnerUser().getId().equals(userId)) {
            throw new CustomException(ErrorCode.ROUTE_FORBIDDEN);
        }
        List<UUID> bakeryIds = routeBakeryRepository.findByRoute_IdOrderBySequenceAsc(routeId)
                .stream()
                .map(rb -> rb.getBakery().getId())
                .toList();
        return new RouteResponse(
                route.getId(),
                route.getTitle(),
                route.getIsPublic(),
                bakeryIds,
                route.getOwnerUser().getId(),
                route.getCreatedAt(),
                route.getUpdatedAt()
        );
    }

    public RouteSummaryPageResponse getUserRoutes(Long userId, int page, int size) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));
        if (user.getStatus() == UserStatus.DELETED) {
            throw new CustomException(ErrorCode.USER_DELETED);
        }
        return toRouteSummaryPageResponse(userId, page, size);
    }

    private RouteSummaryPageResponse toRouteSummaryPageResponse(Long userId, int page, int size) {
        Page<Route> routePage = routeRepository.findByOwnerUser_Id(
                userId, PageRequest.of(page, size));

        List<RouteSummaryResponse> content = routePage.getContent().stream()
                .map(route -> new RouteSummaryResponse(
                        route.getId(),
                        route.getTitle(),
                        route.getIsPublic(),
                        routeBakeryRepository.findByRoute_IdOrderBySequenceAsc(route.getId()).size(),
                        route.getOwnerUser().getId(),
                        route.getCreatedAt()
                ))
                .toList();

        return new RouteSummaryPageResponse(
                content,
                page,
                size,
                routePage.getTotalElements(),
                routePage.getTotalPages(),
                routePage.hasNext()
        );
    }

    private UserResponse toUserResponse(User user) {
        return new UserResponse(
                user.getId(),
                user.getNickname(),
                user.getCreatedAt(),
                user.getUpdatedAt()
        );
    }
}
