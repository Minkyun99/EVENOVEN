package com.evenoven.api.user.service;

import com.evenoven.api.auth.service.KakaoApiClient;
import com.evenoven.api.bakery.dto.response.BakerySummaryResponse;
import com.evenoven.api.bakery.entity.Bakery;
import com.evenoven.api.bakery.repository.BakeryRepository;
import com.evenoven.api.chat.repository.ChatMessageRepository;
import com.evenoven.api.chat.repository.ChatSessionRepository;
import com.evenoven.api.chat.entity.ChatSession;
import com.evenoven.api.chat.service.ChatMemoryService;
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
import com.evenoven.api.user.dto.response.UserRecommendationResponse;
import com.evenoven.api.user.dto.response.UserResponse;
import com.evenoven.api.user.entity.User;
import com.evenoven.api.user.entity.UserStatus;
import com.evenoven.api.user.repository.UserRepository;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.*;
import java.util.stream.Collectors;

@Slf4j
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class UserService {

    private static final int RECOMMENDATION_COUNT = 3;

    private final UserRepository userRepository;
    private final ReviewRepository reviewRepository;
    private final ReviewResponseMapper reviewResponseMapper;
    private final RandomNicknameService randomNicknameService;
    private final RouteRepository routeRepository;
    private final RouteBakeryRepository routeBakeryRepository;
    private final BakeryRepository bakeryRepository;
    private final ObjectMapper objectMapper;
    private final ChatSessionRepository chatSessionRepository;
    private final ChatMessageRepository chatMessageRepository;
    private final ChatMemoryService chatMemoryService;
    private final KakaoApiClient kakaoApiClient;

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

        // 1. 리뷰 비활성화 (is_active = false, user_id = null) - 키워드 추출용 데이터 유지
        reviewRepository.deactivateAllByUserId(userId);

        // 2. 채팅 세션 및 메시지 삭제 (Redis + RDB)
        List<ChatSession> chatSessions = chatSessionRepository.findAllByUser_Id(userId);
        for (ChatSession session : chatSessions) {
            chatMemoryService.deleteMessages(session.getId());
            chatMemoryService.deleteShortMemory(session.getId());
            chatMessageRepository.deleteAllByChatSession_Id(session.getId());
        }
        chatSessionRepository.deleteAll(chatSessions);

        // 3. 루트 삭제 (RouteBakery 먼저 삭제 후 Route 삭제)
        List<Route> routes = routeRepository.findAllByOwnerUser_Id(userId);
        for (Route route : routes) {
            routeBakeryRepository.deleteAllByRoute_Id(route.getId());
        }
        routeRepository.deleteAll(routes);

        // 4. 카카오 연동 해제 (실패해도 탈퇴는 진행)
        try {
            kakaoApiClient.unlinkUser(user.getOauthProviderId());
        } catch (Exception e) {
            log.warn("[UserService] kakao unlink failed for userId={}: {}", userId, e.getMessage());
        }

        // 5. 유저 DB 삭제
        userRepository.delete(user);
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
        List<BakerySummaryResponse> bakeries = routeBakeryRepository.findByRoute_IdOrderBySequenceAsc(routeId)
                .stream()
                .map(rb -> BakerySummaryResponse.from(rb.getBakery()))
                .toList();
        return new RouteResponse(
                route.getId(),
                route.getTitle(),
                route.getIsPublic(),
                bakeries,
                route.getOwnerUser().getId(),
                route.getOwnerUser().getNickname(),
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
                .map(route -> {
                    List<com.evenoven.api.route.entity.RouteBakery> routeBakeries =
                            routeBakeryRepository.findByRoute_IdOrderBySequenceAsc(route.getId());
                    List<com.evenoven.api.bakery.dto.response.BakerySummaryResponse> bakeries = routeBakeries.stream()
                            .map(rb -> com.evenoven.api.bakery.dto.response.BakerySummaryResponse.from(rb.getBakery()))
                            .toList();
                    return new RouteSummaryResponse(
                            route.getId(),
                            route.getTitle(),
                            route.getIsPublic(),
                            bakeries.size(),
                            bakeries,
                            route.getOwnerUser().getId(),
                            route.getOwnerUser().getNickname(),
                            route.getCreatedAt()
                    );
                })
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

    public UserRecommendationResponse getRecommendation(Long userId) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));

        List<String> keywords = parsePreferenceKeywords(user.getPreferenceKeywords());

        // 키워드 없으면 빈 리스트 반환
        if (keywords.isEmpty()) {
            return new UserRecommendationResponse(List.of());
        }

        // 키워드별 rawData 매칭 → 중복 제거
        Set<UUID> seen = new LinkedHashSet<>();
        List<Bakery> candidates = new ArrayList<>();
        for (String keyword : keywords) {
            for (Bakery bakery : bakeryRepository.findByRawDataContainingKeyword(keyword)) {
                if (seen.add(bakery.getId())) {
                    candidates.add(bakery);
                }
            }
        }

        // 3개 미만이면 그대로 반환, 3개 이상이면 랜덤 추출
        if (candidates.size() < RECOMMENDATION_COUNT) {
            List<BakerySummaryResponse> result = candidates.stream()
                    .map(BakerySummaryResponse::from)
                    .collect(Collectors.toList());
            return new UserRecommendationResponse(result);
        }

        Collections.shuffle(candidates);
        List<BakerySummaryResponse> result = candidates.stream()
                .limit(RECOMMENDATION_COUNT)
                .map(BakerySummaryResponse::from)
                .collect(Collectors.toList());

        return new UserRecommendationResponse(result);
    }

    private List<String> parsePreferenceKeywords(String preferenceKeywords) {
        if (preferenceKeywords == null || preferenceKeywords.isBlank()) {
            return List.of();
        }
        try {
            return objectMapper.readValue(preferenceKeywords, new TypeReference<List<String>>() {});
        } catch (Exception e) {
            log.warn("preferenceKeywords 파싱 실패: {}", preferenceKeywords);
            return List.of();
        }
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
