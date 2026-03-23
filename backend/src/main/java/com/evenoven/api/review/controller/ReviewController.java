package com.evenoven.api.review.controller;

import com.evenoven.api.global.response.ApiResponse;
import com.evenoven.api.review.dto.request.ReviewRequest;
import com.evenoven.api.review.dto.response.ReviewPageResponse;
import com.evenoven.api.review.dto.response.ReviewResponse;
import com.evenoven.api.review.service.ReviewService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.UUID;

@Tag(name = "Review", description = "리뷰 API")
@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1")
public class ReviewController {

    private final ReviewService reviewService;

    @SecurityRequirement(name = "bearerAuth")
    @Operation(
            summary = "리뷰 작성",
            description = """
                특정 빵집에 리뷰를 작성합니다.
                                
                ### 제약사항
                - 인증이 필요합니다.
                - rating: 0 이상 5 이하
                - content: 최대 500자
                - visitDate: 방문일(date)
                - waitingTime: 대기시간 enum 값 사용
                - purchases: 선택, 구매 항목/가격 배열
                - imageUrls: 프론트에서 업로드한 이미지 URL 목록, 최대 5개
                                
                ### 에러 코드
                | HTTP 상태 | 에러 코드 | 설명 |
                |---|---|---|
                | 400 | REVIEW_INVALID_RATING | 평점 범위 오류 |
                | 400 | REVIEW_CONTENT_TOO_LONG | 리뷰 내용 500자 초과 |
                | 400 | REVIEW_INVALID_VISIT_DATE | 방문일 형식 오류 |
                | 400 | REVIEW_INVALID_WAITING_TIME | 대기시간 enum 값 오류 |
                | 400 | REVIEW_IMAGE_LIMIT_EXCEEDED | 이미지 개수 제한 초과 |
                | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
                | 404 | BAKERY_NOT_FOUND | 존재하지 않는 빵집 |
                | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
                """
    )
    @PostMapping("/bakeries/{bakeryId}/reviews")
    public ResponseEntity<ApiResponse<ReviewResponse>> createReview(
            @Parameter(description = "빵집 ID(UUID)", example = "11111111-1111-1111-1111-111111111111")
            @PathVariable UUID bakeryId,
            @RequestAttribute("userId") Long userId,
            @Valid @RequestBody ReviewRequest request
    ) {
        ReviewResponse response = reviewService.createReview(bakeryId, userId, request);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(summary = "리뷰 목록 조회", description = """
            특정 빵집에 작성된 리뷰 목록을 조회합니다.
                        
            ### 제약사항
            - bakeryId는 존재하는 빵집 ID여야 합니다.
            - 페이지네이션 size 기본값은 5입니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 404 | BAKERY_NOT_FOUND | 존재하지 않는 빵집 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/bakeries/{bakeryId}/reviews")
    public ResponseEntity<ApiResponse<ReviewPageResponse>> getBakeryReviews(
            @Parameter(description = "빵집 ID(UUID)", example = "11111111-1111-1111-1111-111111111111")
            @PathVariable UUID bakeryId,

            @Parameter(description = "페이지 번호(0부터 시작)", example = "0")
            @RequestParam(defaultValue = "0") int page,

            @Parameter(description = "페이지당 조회 개수", example = "5")
            @RequestParam(defaultValue = "5") int size
    ) {
        ReviewPageResponse response = reviewService.getBakeryReviews(bakeryId, page, size);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(summary = "리뷰 상세 조회", description = """
            특정 리뷰의 상세 정보를 조회합니다.
                        
            ### 제약사항
            - reviewId는 존재하는 리뷰 ID여야 합니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 404 | REVIEW_NOT_FOUND | 존재하지 않는 리뷰 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/reviews/{reviewId}")
    public ResponseEntity<ApiResponse<ReviewResponse>> getReviewDetail(
            @Parameter(description = "리뷰 ID", example = "101")
            @PathVariable Long reviewId) {
        ReviewResponse response = reviewService.getReviewDetail(reviewId);

        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "리뷰 수정", description = """
            작성한 리뷰를 수정합니다.
                        
            ### 제약사항
            - 인증이 필요합니다.
            - 본인이 작성한 리뷰만 수정 가능합니다.
            - rating: 0 이상 5 이하
            - content: 최대 500자
            - visitDate: 방문일(date)
            - waitingTime: 대기시간 enum 값 사용
            - purchases: 선택, 구매 항목/가격 배열
            - imageUrls: 프론트에서 업로드한 이미지 URL 목록, 최대 5개
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 400 | REVIEW_INVALID_RATING | 평점 범위 오류 |
            | 400 | REVIEW_CONTENT_TOO_LONG | 리뷰 내용 500자 초과 |
            | 400 | REVIEW_INVALID_VISIT_DATE | 방문일 형식 오류 |
            | 400 | REVIEW_INVALID_WAITING_TIME | 대기시간 enum 값 오류 |
            | 400 | REVIEW_IMAGE_LIMIT_EXCEEDED | 이미지 개수 제한 초과 |
            | 400 | REVIEW_IMAGE_TOO_LARGE | 이미지 용량 제한 초과 |
            | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
            | 403 | REVIEW_FORBIDDEN | 수정 권한 없음 |
            | 404 | REVIEW_NOT_FOUND | 존재하지 않는 리뷰 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @PatchMapping("/reviews/{reviewId}")
    public ResponseEntity<ApiResponse<ReviewResponse>> updateReview(
            @Parameter(description = "리뷰 ID", example = "101")
            @PathVariable Long reviewId,
            @RequestAttribute("userId") Long userId,
            @Valid @RequestBody ReviewRequest request
    ) {
        ReviewResponse response = reviewService.updateReview(reviewId, userId, request);
        return ResponseEntity.ok(ApiResponse.success(response, "리뷰 수정 완료"));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "리뷰 삭제", description = """
            작성한 리뷰를 삭제합니다.
                        
            ### 제약사항
            - 인증이 필요합니다.
            - 본인이 작성한 리뷰만 삭제할 수 있습니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
            | 403 | REVIEW_FORBIDDEN | 삭제 권한 없음 |
            | 404 | REVIEW_NOT_FOUND | 존재하지 않는 리뷰 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @DeleteMapping("/reviews/{reviewId}")
    public ResponseEntity<ApiResponse<Void>> deleteReview(
            @Parameter(description = "리뷰 ID", example = "101")
            @PathVariable Long reviewId,
            @RequestAttribute("userId") Long userId
    ) {
        reviewService.deleteReview(reviewId, userId);
        return ResponseEntity.ok(ApiResponse.<Void>success(null, "리뷰 삭제 완료"));
    }
}
