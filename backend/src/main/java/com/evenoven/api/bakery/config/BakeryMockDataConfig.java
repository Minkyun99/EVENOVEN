package com.evenoven.api.bakery.config;

import com.evenoven.api.bakery.entity.Bakery;
import com.evenoven.api.bakery.repository.BakeryRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.boot.CommandLineRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;

import java.util.List;
import java.util.UUID;

@Configuration
@RequiredArgsConstructor
@Profile("local")
public class BakeryMockDataConfig {

    private final BakeryRepository bakeryRepository;

    @Bean
    public CommandLineRunner initBakeryMockData() {
        return args -> {
            if (bakeryRepository.count() > 0) {
                return;
            }

            String bakery1RawData = """
                    {
                      "name": "성심당 본점",
                      "category": "베이커리",
                      "district": "중구",
                      "road_address": "대전 중구 대종로 480",
                      "jibun_address": "대전 중구 은행동 145",
                      "phone": "1588-8069",
                      "business_hours_raw": "매일 08:00 - 22:00",
                      "monday": "08:00 - 22:00",
                      "tuesday": "08:00 - 22:00",
                      "wednesday": "08:00 - 22:00",
                      "thursday": "08:00 - 22:00",
                      "friday": "08:00 - 22:00",
                      "saturday": "08:00 - 22:00",
                      "sunday": "08:00 - 22:00",
                      "slug_en": "sungsimdang-main",
                      "url": "https://example.com/1",
                      "latitude": "36.3277",
                      "longitude": "127.4275",
                      "rating": 4.8,
                      "waiting_prediction": {
                        "predictions": {
                          "월요일": { "predicted_wait_minutes": 2.0 },
                          "화요일": { "predicted_wait_minutes": 1.0 },
                          "수요일": { "predicted_wait_minutes": 3.0 },
                          "목요일": { "predicted_wait_minutes": 2.0 },
                          "금요일": { "predicted_wait_minutes": 5.0 },
                          "토요일": { "predicted_wait_minutes": 8.0 },
                          "일요일": { "predicted_wait_minutes": 6.0 }
                        },
                        "peak_times": {
                          "busiest_days": [
                            { "day": "토요일", "avg_wait": 8.0 },
                            { "day": "일요일", "avg_wait": 6.0 },
                            { "day": "금요일", "avg_wait": 5.0 }
                          ],
                          "quietest_days": [
                            { "day": "화요일", "avg_wait": 1.0 },
                            { "day": "월요일", "avg_wait": 2.0 },
                            { "day": "목요일", "avg_wait": 2.0 }
                          ]
                        },
                        "recommendations": [
                          {
                            "type": "best_day",
                            "message": "화요일이 가장 한적합니다 (평균 1분 대기)",
                            "day": "화요일",
                            "priority": 1
                          },
                          {
                            "type": "avoid_day",
                            "message": "토요일은 특히 붐빕니다 (평균 8분 대기)",
                            "day": "토요일",
                            "priority": 2
                          }
                        ]
                      },
                      "keyword_details": {
                        "menu_labels": ["튀김소보로", "판타롱부추빵", "케이크"],
                        "topping_labels": ["치즈", "부추"],
                        "taste_labels": ["고소한", "짭짤한"],
                        "texture_labels": ["바삭한"],
                        "store_labels": ["선물하기 좋아요", "유명해요"],
                        "final_keywords": ["튀김소보로", "판타롱부추빵", "케이크", "치즈", "부추", "고소한", "짭짤한", "바삭한", "선물하기 좋아요", "유명해요"],
                        "keyword_stats": {
                          "튀김소보로": { "pos_count": 25, "ratio": 0.25 },
                          "판타롱부추빵": { "pos_count": 18, "ratio": 0.18 },
                          "케이크": { "pos_count": 9, "ratio": 0.09 },
                          "치즈": { "pos_count": 7, "ratio": 0.07 }
                        }
                      }
                    }
                    """;

            String bakery2RawData = """
                    {
                      "name": "성심당 DCC점",
                      "category": "베이커리",
                      "district": "유성구",
                      "road_address": "대전 유성구 엑스포로 107",
                      "jibun_address": "대전 유성구 도룡동 4-19",
                      "phone": "042-000-0000",
                      "business_hours_raw": "매일 09:00 - 21:00",
                      "monday": "09:00 - 21:00",
                      "tuesday": "09:00 - 21:00",
                      "wednesday": "09:00 - 21:00",
                      "thursday": "09:00 - 21:00",
                      "friday": "09:00 - 21:00",
                      "saturday": "09:00 - 21:00",
                      "sunday": "09:00 - 21:00",
                      "slug_en": "sungsimdang-dcc",
                      "url": "https://example.com/2",
                      "latitude": "36.3765",
                      "longitude": "127.3867",
                      "rating": 4.6,
                      "waiting_prediction": {
                        "predictions": {
                          "월요일": { "predicted_wait_minutes": 0.0 },
                          "화요일": { "predicted_wait_minutes": 0.0 },
                          "수요일": { "predicted_wait_minutes": 1.0 },
                          "목요일": { "predicted_wait_minutes": 1.0 },
                          "금요일": { "predicted_wait_minutes": 2.0 },
                          "토요일": { "predicted_wait_minutes": 4.0 },
                          "일요일": { "predicted_wait_minutes": 3.0 }
                        },
                        "peak_times": {
                          "busiest_days": [
                            { "day": "토요일", "avg_wait": 4.0 },
                            { "day": "일요일", "avg_wait": 3.0 },
                            { "day": "금요일", "avg_wait": 2.0 }
                          ],
                          "quietest_days": [
                            { "day": "월요일", "avg_wait": 0.0 },
                            { "day": "화요일", "avg_wait": 0.0 },
                            { "day": "수요일", "avg_wait": 1.0 }
                          ]
                        },
                        "recommendations": [
                          {
                            "type": "low_wait",
                            "message": "평일에는 비교적 대기 시간이 짧은 매장입니다",
                            "priority": 1
                          },
                          {
                            "type": "avoid_day",
                            "message": "토요일은 특히 붐빕니다 (평균 4분 대기)",
                            "day": "토요일",
                            "priority": 2
                          }
                        ]
                      },
                      "keyword_details": {
                        "menu_labels": ["샌드위치", "케이크", "빵"],
                        "topping_labels": ["딸기", "치즈"],
                        "taste_labels": ["부드러운"],
                        "texture_labels": [],
                        "store_labels": ["매장이 넓어요", "깔끔해요"],
                        "final_keywords": ["샌드위치", "케이크", "빵", "딸기", "치즈", "부드러운", "매장이 넓어요", "깔끔해요"],
                        "keyword_stats": {
                          "샌드위치": { "pos_count": 12, "ratio": 0.12 },
                          "케이크": { "pos_count": 10, "ratio": 0.10 },
                          "빵": { "pos_count": 14, "ratio": 0.14 }
                        }
                      }
                    }
                    """;

            String bakery3RawData = """
                    {
                      "name": "몽심",
                      "category": "베이커리",
                      "district": "마포구",
                      "road_address": "서울 마포구 어딘가 123",
                      "jibun_address": "서울 마포구 어딘가 45-1",
                      "phone": "02-123-4567",
                      "business_hours_raw": "월-금 10:00 - 20:00, 주말 휴무",
                      "monday": "10:00 - 20:00",
                      "tuesday": "10:00 - 20:00",
                      "wednesday": "10:00 - 20:00",
                      "thursday": "10:00 - 20:00",
                      "friday": "10:00 - 20:00",
                      "saturday": "휴무",
                      "sunday": "휴무",
                      "slug_en": "mongsim",
                      "url": "https://example.com/3",
                      "latitude": "37.555",
                      "longitude": "126.923",
                      "rating": 4.3,
                      "waiting_prediction": {
                        "predictions": {
                          "월요일": { "predicted_wait_minutes": 0.0 },
                          "화요일": { "predicted_wait_minutes": 0.0 },
                          "수요일": { "predicted_wait_minutes": 1.0 },
                          "목요일": { "predicted_wait_minutes": 1.0 },
                          "금요일": { "predicted_wait_minutes": 2.0 },
                          "토요일": { "predicted_wait_minutes": 0.0 },
                          "일요일": { "predicted_wait_minutes": 0.0 }
                        },
                        "peak_times": {
                          "busiest_days": [
                            { "day": "금요일", "avg_wait": 2.0 },
                            { "day": "수요일", "avg_wait": 1.0 },
                            { "day": "목요일", "avg_wait": 1.0 }
                          ],
                          "quietest_days": [
                            { "day": "월요일", "avg_wait": 0.0 },
                            { "day": "화요일", "avg_wait": 0.0 },
                            { "day": "토요일", "avg_wait": 0.0 }
                          ]
                        },
                        "recommendations": [
                          {
                            "type": "low_wait",
                            "message": "전반적으로 대기 시간이 짧은 매장입니다",
                            "priority": 1
                          }
                        ]
                      },
                      "keyword_details": {
                        "menu_labels": ["소금빵", "쿠키", "식빵"],
                        "topping_labels": ["버터", "초코"],
                        "taste_labels": ["고소한", "달콤한"],
                        "texture_labels": ["쫄깃한"],
                        "store_labels": ["조용해요", "친절해요"],
                        "final_keywords": ["소금빵", "쿠키", "식빵", "버터", "초코", "고소한", "달콤한", "쫄깃한", "조용해요", "친절해요"],
                        "keyword_stats": {
                          "소금빵": { "pos_count": 11, "ratio": 0.11 },
                          "쿠키": { "pos_count": 8, "ratio": 0.08 },
                          "식빵": { "pos_count": 6, "ratio": 0.06 }
                        }
                      }
                    }
                    """;

            Bakery bakery1 = Bakery.builder()
                    .id(UUID.fromString("11111111-1111-1111-1111-111111111111"))
                    .name("성심당 본점")
                    .category("베이커리")
                    .district("중구")
                    .roadAddress("대전 중구 대종로 480")
                    .jibunAddress("대전 중구 은행동 145")
                    .phone("1588-8069")
                    .url("https://example.com/1")
                    .slug("sungsimdang-main")
                    .latitude(36.3277)
                    .longitude(127.4275)
                    .rating(4.8)
                    .textRate(4.7)
                    .floatRate(4.8)
                    .userRate(4.9)
                    .businessHoursRaw("매일 08:00-22:00")
                    .monday("08:00-22:00")
                    .tuesday("08:00-22:00")
                    .wednesday("08:00-22:00")
                    .thursday("08:00-22:00")
                    .friday("08:00-22:00")
                    .saturday("08:00-22:00")
                    .sunday("08:00-22:00")
                    .rawData(bakery1RawData)
                    .build();

            Bakery bakery2 = Bakery.builder()
                    .id(UUID.fromString("22222222-2222-2222-2222-222222222222"))
                    .name("성심당 DCC점")
                    .category("베이커리")
                    .district("유성구")
                    .roadAddress("대전 유성구 엑스포로 107")
                    .jibunAddress("대전 유성구 도룡동 4-19")
                    .phone("042-000-0000")
                    .url("https://example.com/2")
                    .slug("sungsimdang-dcc")
                    .latitude(36.3765)
                    .longitude(127.3867)
                    .rating(4.6)
                    .textRate(4.5)
                    .floatRate(4.6)
                    .userRate(4.7)
                    .businessHoursRaw("매일 09:00-21:00")
                    .monday("09:00-21:00")
                    .tuesday("09:00-21:00")
                    .wednesday("09:00-21:00")
                    .thursday("09:00-21:00")
                    .friday("09:00-21:00")
                    .saturday("09:00-21:00")
                    .sunday("09:00-21:00")
                    .rawData(bakery2RawData)
                    .build();

            Bakery bakery3 = Bakery.builder()
                    .id(UUID.fromString("33333333-3333-3333-3333-333333333333"))
                    .name("몽심")
                    .category("베이커리")
                    .district("마포구")
                    .roadAddress("서울 마포구 어딘가 123")
                    .jibunAddress("서울 마포구 어딘가 45-1")
                    .phone("02-123-4567")
                    .url("https://example.com/3")
                    .slug("mongsim")
                    .latitude(37.555)
                    .longitude(126.923)
                    .rating(4.3)
                    .textRate(4.2)
                    .floatRate(4.3)
                    .userRate(4.4)
                    .businessHoursRaw("월-금 10:00-20:00")
                    .monday("10:00-20:00")
                    .tuesday("10:00-20:00")
                    .wednesday("10:00-20:00")
                    .thursday("10:00-20:00")
                    .friday("10:00-20:00")
                    .saturday("휴무")
                    .sunday("휴무")
                    .rawData(bakery3RawData)
                    .build();

            bakeryRepository.saveAll(List.of(bakery1, bakery2, bakery3));
        };
    }
}