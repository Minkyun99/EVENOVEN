package com.evenoven.api.bakery.controller;

import com.evenoven.api.bakery.dto.response.BakeryDetailResponse;
import com.evenoven.api.bakery.dto.response.BakerySummaryPageResponse;
import com.evenoven.api.bakery.dto.response.BakerySummaryResponse;
import com.evenoven.api.bakery.service.BakeryService;
import com.evenoven.api.global.response.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.UUID;

@Tag(name = "Bakery", description = "빵집 API")
@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1/bakeries")
public class BakeryController {

    private final BakeryService bakeryService;

    @Operation(summary = "빵집 목록 조회", description = """
            등록된 빵집 목록을 조회합니다.
                        
            ### 제약사항
            - 별도의 인증 없이 조회 가능합니다.
            - 페이지네이션 size 기본값은 5입니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping()
    public ResponseEntity<ApiResponse<BakerySummaryPageResponse>> getBakeries(
            @Parameter(description = "페이지 번호(0부터 시작)", example = "0")
            @RequestParam(defaultValue = "0") int page,

            @Parameter(description = "페이지당 조회 개수", example = "5")
            @RequestParam(defaultValue = "5") int size
    ) {
        BakerySummaryPageResponse response = bakeryService.getBakeries(page, size);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(summary = "빵집 상세 조회", description = """
            특정 빵집의 상세 정보를 조회합니다.
            UUID는 조회용 식별자이고 slug는 노출용 문자열이므로 역할이 분리됩니다.
                        
            ### 제약사항
            - bakeryId는 존재하는 UUID여야 합니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 404 | BAKERY_NOT_FOUND | 존재하지 않는 빵집 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/{bakerySlug}/{bakeryId}")
    public ResponseEntity<ApiResponse<BakeryDetailResponse>> getBakeryDetail(
            @Parameter(description = "빵집 ID(UUID)", example = "550e8400-e29b-41d4-a716-446655440000")
            @PathVariable UUID bakeryId,

            @Parameter(description = "빵집 슬러그", example = "mongsim")
            @PathVariable String bakerySlug
    ) {
        BakeryDetailResponse response = bakeryService.getBakeryDetail(bakeryId);

        return ResponseEntity.ok(ApiResponse.success(response));
    }
}
