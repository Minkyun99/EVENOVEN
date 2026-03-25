package com.evenoven.api.user.controller;

import com.evenoven.api.global.response.ApiResponse;
import com.evenoven.api.review.dto.response.ReviewPageResponse;
import com.evenoven.api.review.service.ReviewService;
import com.evenoven.api.route.dto.response.RouteResponse;
import com.evenoven.api.route.dto.response.RouteSummaryPageResponse;
import com.evenoven.api.user.dto.response.UserRecommendationResponse;
import com.evenoven.api.user.dto.response.UserResponse;
import com.evenoven.api.user.service.UserService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.constraints.Min;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@Tag(name = "User", description = "회원 API")
@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1/users")
public class UserController {

    private final UserService userService;
    private final ReviewService reviewService;

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "내 정보 조회", description = """
            현재 로그인한 사용자의 정보를 조회합니다.

            ### 제약사항
            - 인증이 필요합니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 401 | AUTH_UNAUTHORIZED | 인증이 필요합니다. |
            | 404 | USER_NOT_FOUND | 사용자 정보를 찾을 수 없습니다. |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/me")
    public ResponseEntity<ApiResponse<UserResponse>> getMyProfile(
            @RequestAttribute("userId") Long userId
    ) {
        UserResponse response = userService.getMyProfile(userId);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(summary = "특정 유저 정보 조회", description = """
            특정 사용자의 프로필 정보를 조회합니다.

            ### 제약사항
            - userId는 존재하는 사용자 ID여야 합니다.
            - 탈퇴한 사용자(DELETED)는 조회 대상에서 제외되거나 비공개 처리될 수 있습니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 404 | USER_NOT_FOUND | 존재하지 않는 사용자 |
            | 410 | USER_DELETED | 탈퇴한 사용자 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/{userId}")
    public ResponseEntity<ApiResponse<UserResponse>> getUserProfile(
            @Parameter(description = "사용자 ID", example = "12")
            @PathVariable Long userId) {
        UserResponse response = userService.getUserProfile(userId);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "회원 탈퇴", description = """
            현재 로그인한 사용자의 계정을 탈퇴 처리합니다.

            ### 제약사항
            - 인증이 필요합니다.
            - 사용자 상태는 ACTIVE/DELETED 정책을 따릅니다.
            - 탈퇴한 사용자는 사용자 검색 결과에서 제외됩니다.
            - 서비스 종료 정책에 따라 관련 세션/대화 데이터는 삭제될 수 있습니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 401 | AUTH_UNAUTHORIZED | 인증이 필요합니다. |
            | 404 | USER_NOT_FOUND | 사용자 정보를 찾을 수 없습니다. |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @DeleteMapping("/me")
    public ResponseEntity<ApiResponse<Void>> deleteMyAccount(
            @RequestAttribute("userId") Long userId
    ) {
        userService.deleteMyAccount(userId);
        return ResponseEntity.ok(ApiResponse.success(null));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "랜덤 닉네임 생성",
            description = """
                    회원가입 또는 프로필 설정 시 사용할 랜덤 닉네임을 생성합니다.

                    ### 제약사항
                    - 별도의 요청 바디는 없습니다.
                    - 인증이 필요합니다.

                    ### 에러 코드
                    | HTTP 상태 | 에러 코드 | 설명 |
                    |---|---|---|
                    | 401 | AUTH_UNAUTHORIZED | 인증이 필요합니다. |
                    | 500 | COMMON_INTERNAL_SERVER_ERROR | 랜덤 닉네임 생성 중 서버 오류 |
                    """)
    @PostMapping("/nickname/random")
    public ResponseEntity<ApiResponse<String>> generateRandomNickname() {
        String nickname = userService.generateRandomNickname();
        return ResponseEntity.ok(ApiResponse.success(nickname));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "내 리뷰 목록 조회", description = """
            현재 로그인한 사용자가 작성한 리뷰 목록을 조회합니다.

            ### 제약사항
            - 인증이 필요합니다.
            - 페이지네이션 size 기본값은 5입니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 401 | AUTH_UNAUTHORIZED | 인증이 필요합니다. |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/me/reviews")
    public ResponseEntity<ApiResponse<ReviewPageResponse>> getMyReviews(
            @RequestAttribute("userId") Long userId,

            @Parameter(description = "페이지 번호(0부터 시작)", example = "0")
            @RequestParam(defaultValue = "0") @Min(0) int page,

            @Parameter(description = "페이지당 조회 개수", example = "5")
            @RequestParam(defaultValue = "5") @Min(1) int size
    ) {
        ReviewPageResponse response = userService.getMyReviews(userId, page, size);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "내 루트 목록 조회", description = """
            현재 로그인한 사용자가 생성한 루트 목록을 조회합니다.

            ### 제약사항
            - 인증이 필요합니다.
            - 페이지네이션 size 기본값은 5입니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 401 | AUTH_UNAUTHORIZED | 인증이 필요합니다. |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/me/routes")
    public ResponseEntity<ApiResponse<RouteSummaryPageResponse>> getMyRoutes(
            @RequestAttribute("userId") Long userId,

            @Parameter(description = "페이지 번호(0부터 시작)", example = "0")
            @RequestParam(defaultValue = "0") int page,

            @Parameter(description = "페이지당 조회 개수", example = "5")
            @RequestParam(defaultValue = "5") int size
    ) {
        RouteSummaryPageResponse response = userService.getMyRoutes(userId, page, size);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(
            summary = "내 루트 상세 조회",
            description = """
                현재 로그인한 사용자의 특정 루트 상세 정보를 조회합니다.

                ### 제약사항
                - 인증이 필요합니다.
                - routeId는 존재하는 루트 ID여야 합니다.

                ### 에러 코드
                | HTTP 상태 | 에러 코드 | 설명 |
                |---|---|---|
                | 401 | AUTH_UNAUTHORIZED | 인증이 필요합니다. |
                | 404 | ROUTE_NOT_FOUND | 루트를 찾을 수 없습니다. |
                | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
                """
    )
    @GetMapping("/me/routes/{routeId}")
    public ResponseEntity<ApiResponse<RouteResponse>> getMyRouteDetail(
            @RequestAttribute("userId") Long userId,
            @Parameter(description = "루트 ID", example = "55")
            @PathVariable Long routeId
    ) {
        RouteResponse response = userService.getMyRouteDetail(userId, routeId);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(
            summary = "유저 취향 기반 빵집 추천",
            description = """
                    유저의 preferenceKeywords(취향 키워드)를 기반으로 빵집을 랜덤 추천합니다.

                    ### 동작 정책
                    - preferenceKeywords가 없으면 빈 목록을 반환합니다.
                    - preferenceKeywords가 있으면 키워드와 매칭되는 빵집을 반환합니다.
                    - 매칭 결과가 3개 미만이면 그대로 반환합니다.
                    - 매칭 결과가 3개 이상이면 랜덤으로 3개를 추출합니다. (새로고침마다 다름)

                    ### 에러 코드
                    | HTTP 상태 | 에러 코드 | 설명 |
                    |---|---|---|
                    | 404 | USER_NOT_FOUND | 존재하지 않는 사용자 |
                    | 410 | USER_DELETED | 탈퇴한 사용자 |
                    """
    )
    @GetMapping("/{userId}/recommendation")
    public ResponseEntity<ApiResponse<UserRecommendationResponse>> getUserRecommendation(
            @Parameter(description = "사용자 ID", example = "12")
            @PathVariable Long userId
    ) {
        return ResponseEntity.ok(ApiResponse.success(userService.getRecommendation(userId)));
    }

    @Operation(summary = "특정 유저 루트 목록 조회", description = """
        특정 사용자가 생성한 루트 목록을 조회합니다.

        ### 제약사항
        - userId는 존재하는 사용자 ID여야 합니다.
        - 탈퇴한 사용자(DELETED)는 조회 대상에서 제외되거나 비공개 처리될 수 있습니다.
        - 페이지네이션 size 기본값은 5입니다.

        ### 에러 코드
        | HTTP 상태 | 에러 코드 | 설명 |
        |---|---|---|
        | 404 | USER_NOT_FOUND | 존재하지 않는 사용자 |
        | 410 | USER_DELETED | 탈퇴한 사용자 |
        | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
        """)
    @GetMapping("/{userId}/routes")
    public ResponseEntity<ApiResponse<RouteSummaryPageResponse>> getUserRoutes(
            @Parameter(description = "사용자 ID", example = "12")
            @PathVariable Long userId,

            @Parameter(description = "페이지 번호(0부터 시작)", example = "0")
            @RequestParam(defaultValue = "0") int page,

            @Parameter(description = "페이지당 조회 개수", example = "5")
            @RequestParam(defaultValue = "5") int size
    ) {
        RouteSummaryPageResponse response = userService.getUserRoutes(userId, page, size);
        return ResponseEntity.ok(ApiResponse.success(response));
    }
}
