package com.evenoven.api.route.controller;

import com.evenoven.api.global.response.ApiResponse;
import com.evenoven.api.route.dto.request.RouteRequest;
import com.evenoven.api.route.dto.response.RouteResponse;
import com.evenoven.api.route.service.RouteService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@Tag(name = "Route", description = "루트 API")
@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1/routes")
public class RouteController {

    private final RouteService routeService;

    @SecurityRequirement(name = "bearerAuth")
    @Operation(
            summary = "AI 추천 루트 저장(생성)",
            description = """
                AI 추천 또는 사용자가 구성한 빵집 루트를 저장합니다.

                ### 제약사항
                - 인증이 필요합니다.
                - bakeryIds는 루트에 포함할 빵집 UUID 목록입니다.
                - title은 최대 50자입니다.
                - bakeryIds는 최소 1개 이상, 최대 15개까지 가능합니다.

                ### 에러 코드
                | HTTP 상태 | 에러 코드 | 설명 |
                |---|---|---|
                | 201 | CREATED | 루트 생성 성공 |
                | 400 | ROUTE_INVALID_REQUEST | 루트 생성 요청 오류 |
                | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
                | 404 | BAKERY_NOT_FOUND | 포함된 빵집이 존재하지 않음 |
                | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
                """
    )
    @PostMapping
    public ResponseEntity<ApiResponse<RouteResponse>> createRoute(
            @RequestAttribute("userId") Long userId,
            @Valid @RequestBody RouteRequest request
    ) {
        RouteResponse response = routeService.createRoute(userId, request);
        return ResponseEntity.status(HttpStatus.CREATED).body(ApiResponse.success(response));
    }

    @Operation(summary = "루트 상세 조회", description = """
            특정 루트의 상세 정보를 조회합니다.

            ### 제약사항
            - routeId는 존재하는 루트 ID여야 합니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 404 | ROUTE_NOT_FOUND | 존재하지 않는 루트 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/{routeId}")
    public ResponseEntity<ApiResponse<RouteResponse>> getRouteDetail(
            @Parameter(description = "루트 ID", example = "55")
            @PathVariable Long routeId) {
        RouteResponse response = routeService.getRouteDetail(routeId);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "루트 수정", description = """
            기존 루트를 수정합니다.

            ### 제약사항
            - 인증이 필요합니다.
            - 본인이 생성한 루트만 수정할 수 있습니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
            | 403 | ROUTE_FORBIDDEN | 수정 권한 없음 |
            | 404 | ROUTE_NOT_FOUND | 존재하지 않는 루트 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @PatchMapping("/{routeId}")
    public ResponseEntity<ApiResponse<RouteResponse>> updateRoute(
            @RequestAttribute("userId") Long userId,
            @Valid @RequestBody RouteRequest request,
            @Parameter(description = "루트 ID", example = "55")
            @PathVariable Long routeId
    ) {
        RouteResponse response = routeService.updateRoute(userId, routeId, request);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "루트 삭제", description = """
            기존 루트를 삭제합니다.

            ### 제약사항
            - 인증이 필요합니다.
            - 본인이 생성한 루트만 삭제할 수 있습니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
            | 403 | ROUTE_FORBIDDEN | 삭제 권한 없음 |
            | 404 | ROUTE_NOT_FOUND | 존재하지 않는 루트 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @DeleteMapping("/{routeId}")
    public ResponseEntity<ApiResponse<Void>> deleteRoute(
            @RequestAttribute("userId") Long userId,
            @Parameter(description = "루트 ID", example = "55")
            @PathVariable Long routeId
    ) {
        routeService.deleteRoute(userId, routeId);
        return ResponseEntity.ok(ApiResponse.success(null));
    }
}
