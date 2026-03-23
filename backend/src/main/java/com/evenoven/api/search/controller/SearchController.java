package com.evenoven.api.search.controller;

import com.evenoven.api.bakery.dto.response.BakerySummaryPageResponse;
import com.evenoven.api.global.response.ApiResponse;
import com.evenoven.api.search.service.SearchService;
import com.evenoven.api.user.dto.response.UserSummaryPageResponse;
import com.evenoven.api.user.dto.response.UserSummaryResponse;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@Validated
@Tag(name = "Search", description = "검색 API")
@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1/search")
public class SearchController {

    private final SearchService searchService;

    @Operation(summary = "빵집 검색(유사도/Top5)", description = """
            검색어 기반으로 빵집을 검색합니다.
                        
            ### 제약사항
            - 검색 결과는 유사도 기반 상위 결과를 반환합니다.(추가예정)
            - 페이지네이션 size 기본값은 5입니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 400 | SEARCH_INVALID_KEYWORD | 검색어 형식 오류 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/bakeries")
    public ResponseEntity<ApiResponse<BakerySummaryPageResponse>> searchBakeries(
            @Parameter(description = "빵집 검색어", example = "성수 소금빵")
            @RequestParam
            @NotBlank(message = "keyword는 필수입니다.")
            @Size(min = 1, max = 50, message = "keyword는 1자 이상 50자 이하여야 합니다.")
            String keyword,

            @Parameter(description = "페이지 번호(0부터 시작)", example = "0")
            @RequestParam(defaultValue = "0")
            @Min(0)
            int page,

            @Parameter(description = "페이지당 조회 개수", example = "5")
            @RequestParam(defaultValue = "5") int size
    ) {
        BakerySummaryPageResponse response = searchService.searchBakeries(keyword, page, size);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(summary = "사용자 검색", description = """
            닉네임 기반으로 사용자를 검색합니다.
                        
            ### 제약사항
            - 검색어는 최소 1자 이상이어야 합니다.
            - 페이지네이션 size 기본값은 5입니다.
            - 탈퇴한 사용자(DELETED)는 검색 결과에서 제외됩니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 400 | SEARCH_INVALID_KEYWORD | 검색어 형식 오류 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/users")
    public ResponseEntity<ApiResponse<UserSummaryPageResponse>> searchUsers(
            @Parameter(description = "검색어(닉네임)", example = "소금빵")
            @RequestParam
            @NotBlank(message = "keyword는 필수입니다.")
            @Size(min = 1, max = 20, message = "keyword는 1자 이상 20자 이하여야 합니다.")
            String keyword,

            @Parameter(description = "페이지 번호(0부터 시작)", example = "0")
            @RequestParam(defaultValue = "0")
            @Min(0) int page,

            @Parameter(description = "페이지당 조회 개수", example = "5")
            @RequestParam(defaultValue = "5")
            int size
    ) {
        UserSummaryPageResponse response = searchService.searchUsers(keyword, page, size);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(summary = "자동완성", description = """
            검색어 자동완성 결과를 조회합니다.
                        
            ### 제약사항
            - 검색어는 최소 1자 이상이어야 합니다.
            - 페이지네이션 size 기본값은 5입니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 400 | SEARCH_INVALID_KEYWORD | 검색어 형식 오류 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @GetMapping("/suggestions")
    public ResponseEntity<ApiResponse<List<String>>> getSearchSuggestions(
            @Parameter(description = "자동완성 대상 검색어", example = "몽")
            @RequestParam
            @NotBlank(message = "keyword는 필수입니다.")
            @Size(min = 1, max = 50, message = "keyword는 1자 이상 50자 이하여야 합니다.")
            String keyword,

            @Parameter(description = "자동완성 결과 개수", example = "5")
            @RequestParam(defaultValue = "5") int size
    ) {
        List<String> suggestions = searchService.getSearchSuggestions(keyword, size);
        return ResponseEntity.ok(ApiResponse.success(suggestions));
    }
}
