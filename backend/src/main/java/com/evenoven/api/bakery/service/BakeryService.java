package com.evenoven.api.bakery.service;

import com.evenoven.api.bakery.dto.response.*;
import com.evenoven.api.bakery.entity.Bakery;
import com.evenoven.api.bakery.repository.BakeryRepository;
import com.evenoven.api.global.error.ErrorCode;
import com.evenoven.api.global.exception.CustomException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Service;

import java.util.*;

@Service
@RequiredArgsConstructor
public class BakeryService {
    private final BakeryRepository bakeryRepository;
    private final ObjectMapper objectMapper;

    public BakerySummaryPageResponse getBakeries(int page, int size) {
        if (page < 0 || size <= 0) {
            throw new CustomException(ErrorCode.COMMON_BAD_REQUEST);
        }
        Pageable pageable = PageRequest.of(page, size);
        Page<Bakery> bakeryPage = bakeryRepository.findAll(pageable);

        return BakerySummaryPageResponse.from(
                bakeryPage.map(BakerySummaryResponse::from)
        );
    }

    public BakeryDetailResponse getBakeryDetail(UUID bakeryId) {
        Bakery bakery = bakeryRepository.findById(bakeryId)
                .orElseThrow(() -> new CustomException(ErrorCode.BAKERY_NOT_FOUND));

        JsonNode rawNode = parseRawData(bakery.getRawData());

        return BakeryDetailResponse.builder()
                .id(bakery.getId())
                .name(bakery.getName())
                .category(bakery.getCategory())
                .district(bakery.getDistrict())
                .roadAddress(bakery.getRoadAddress())
                .jibunAddress(bakery.getJibunAddress())
                .phone(bakery.getPhone())
                .url(bakery.getUrl())
                .slug(bakery.getSlug())
                .latitude(bakery.getLatitude())
                .longitude(bakery.getLongitude())
                .rating(BakeryDetailResponse.calculateBakeryRating(bakery))
                .businessHours(toBusinessHours(bakery))
                .waitingPrediction(toWaitingPrediction(rawNode.path("waiting_prediction")))
                .keywordDetails(toKeywordDetails(rawNode.path("keyword_details")))
                .createdAt(bakery.getCreatedAt())
                .updatedAt(bakery.getUpdatedAt())
                .build();
    }

    private JsonNode parseRawData(String rawData) {
        // JSON을 JsonNode라는 트리 형태로 가져옴
        if (rawData == null || rawData.isBlank()) {
            return objectMapper.createObjectNode();
        }

        try {
            return objectMapper.readTree(rawData);
        } catch (Exception e) {
            throw new CustomException(ErrorCode.COMMON_INTERNAL_SERVER_ERROR);
        }
    }

    private BusinessHoursResponse toBusinessHours(Bakery bakery) {
        return BusinessHoursResponse.builder()
                .monday(bakery.getMonday())
                .tuesday(bakery.getTuesday())
                .wednesday(bakery.getWednesday())
                .thursday(bakery.getThursday())
                .friday(bakery.getFriday())
                .saturday(bakery.getSaturday())
                .sunday(bakery.getSunday())
                .build();
    }

    private WaitingPredictionResponse toWaitingPrediction(JsonNode node) {
        if (node == null || node.isMissingNode() || node.isNull()) {
            return null;
        }

        JsonNode predictionsNode = node.path("predictions");
        if (predictionsNode.isMissingNode() || predictionsNode.isNull()) {
            return null;
        }

        Map<String, WaitingPredictionDayResponse> dayPredictions = new LinkedHashMap<>();
        List<String> days = List.of("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일");

        for (String day : days) {
            JsonNode dayNode = predictionsNode.path(day);

            if (!dayNode.isMissingNode() && !dayNode.isNull()) {
                dayPredictions.put(
                        day,
                        WaitingPredictionDayResponse.builder()
                                .predictedWaitMinutes(
                                        dayNode.has("predicted_wait_minutes")
                                                ? dayNode.path("predicted_wait_minutes").asDouble()
                                                : null
                                )
                                .build()
                );
            }
        }

        return WaitingPredictionResponse.builder()
                .predictions(dayPredictions)
                .peakTimes(toPeakTimes(node.path("peak_times")))
                .recommendations(toRecommendations(node.path("recommendations")))
                .build();
    }

    private PeakTimesResponse toPeakTimes(JsonNode node) {
        if (node == null || node.isMissingNode() || node.isNull()) {
            return null;
        }

        return PeakTimesResponse.builder()
                .busiestDays(toPeakDayList(node.path("busiest_days")))
                .quietestDays(toPeakDayList(node.path("quietest_days")))
                .build();

    }

    private List<PeakDayResponse> toPeakDayList(JsonNode arrayNode) {
        if (arrayNode == null || !arrayNode.isArray()) {
            return List.of();
        }

        List<PeakDayResponse> result = new ArrayList<>();

        for (JsonNode item : arrayNode) {
            result.add(
                    PeakDayResponse.builder()
                            .day(item.path("day").asText(null))
                            .avgWait(item.has("avg_wait") ? item.path("avg_wait").asDouble() : null)
                            .build()
            );
        }

        return result;
    }

    private List<RecommendationResponse> toRecommendations(JsonNode arrayNode) {
        if (arrayNode == null || !arrayNode.isArray()) {
            return List.of();
        }

        List<RecommendationResponse> result = new ArrayList<>();

        for (JsonNode item : arrayNode) {
            result.add(
                    RecommendationResponse.builder()
                            .type(item.path("type").asText(null))
                            .message(item.path("message").asText(null))
                            .day(item.has("day") ? item.path("day").asText() : null)
                            .priority(item.has("priority") ? item.path("priority").asInt() : null)
                            .build()
            );
        }

        return result;
    }

    private KeywordDetailsResponse toKeywordDetails(JsonNode node) {
        if (node == null || node.isMissingNode() || node.isNull()) {
            return null;
        }

        return KeywordDetailsResponse.builder()
                .menuLabels(toStringList(node.path("menu_labels")))
                .toppingLabels(toStringList(node.path("topping_labels")))
                .tasteLabels(toStringList(node.path("taste_labels")))
                .textureLabels(toStringList(node.path("texture_labels")))
                .storeLabels(toStringList(node.path("store_labels")))
                .finalKeywords(toStringList(node.path("final_keywords")))
                .keywordStats(toKeywordStats(node.path("keyword_stats")))
                .build();
    }


    private List<String> toStringList(JsonNode arrayNode) {
        if (arrayNode == null || !arrayNode.isArray()) {
            return List.of();
        }

        List<String> result = new ArrayList<>();

        for (JsonNode item : arrayNode) {
            result.add(item.asText());
        }

        return result;
    }

    private Map<String, KeywordStatResponse> toKeywordStats(JsonNode node) {
        if (node == null || node.isMissingNode() || node.isNull() || !node.isObject()) {
            return Map.of();
        }

        Map<String, KeywordStatResponse> result = new LinkedHashMap<>();
        Iterator<String> fieldNames = node.fieldNames();

        while (fieldNames.hasNext()) {
            String keyword = fieldNames.next();
            JsonNode statNode = node.path(keyword);

            result.put(
                    keyword,
                    KeywordStatResponse.builder()
                            .posCount(statNode.has("pos_count") ? statNode.path("pos_count").asInt() : null)
                            .ratio(statNode.has("ratio") ? statNode.path("ratio").asDouble() : null)
                            .build()
            );
        }

        return result;
    }
}
