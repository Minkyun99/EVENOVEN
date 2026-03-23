package com.evenoven.api.global.init;

import com.evenoven.api.auth.entity.OAuthProvider;
import com.evenoven.api.bakery.entity.Bakery;
import com.evenoven.api.bakery.repository.BakeryRepository;
import com.evenoven.api.route.entity.Route;
import com.evenoven.api.route.entity.RouteBakery;
import com.evenoven.api.route.repository.RouteBakeryRepository;
import com.evenoven.api.route.repository.RouteRepository;
import com.evenoven.api.user.entity.User;
import com.evenoven.api.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.UUID;

@Slf4j
@Component
@Profile("local")
@RequiredArgsConstructor
public class RouteDataInitializer implements ApplicationRunner {

    private final UserRepository userRepository;
    private final BakeryRepository bakeryRepository;
    private final RouteRepository routeRepository;
    private final RouteBakeryRepository routeBakeryRepository;

    @Override
    @Transactional
    public void run(ApplicationArguments args) {
        if (routeRepository.count() > 0) {
            log.info("[RouteDataInitializer] 루트 데이터가 이미 존재하여 초기화를 건너뜁니다.");
            return;
        }

        User user = getOrCreateTestUser();
        List<Bakery> bakeries = getOrCreateTestBakeries();
        createTestRoutes(user, bakeries);

        log.info("[RouteDataInitializer] 루트 목 데이터 초기화 완료");
    }

    private User getOrCreateTestUser() {
        return userRepository.findAll().stream()
                .filter(u -> "테스트유저".equals(u.getNickname()))
                .findFirst()
                .orElseGet(() -> userRepository.save(User.builder()
                        .nickname("테스트유저")
                        .oauthProvider(OAuthProvider.KAKAO)
                        .oauthProviderId("test-kakao-id-001")
                        .build()));
    }

    private List<Bakery> getOrCreateTestBakeries() {
        UUID id1 = UUID.fromString("00000000-0000-0000-0000-000000000001");
        UUID id2 = UUID.fromString("00000000-0000-0000-0000-000000000002");
        UUID id3 = UUID.fromString("00000000-0000-0000-0000-000000000003");

        Bakery b1 = bakeryRepository.findById(id1).orElseGet(() ->
                bakeryRepository.save(Bakery.builder()
                        .id(id1).name("성수동 브레드")
                        .roadAddress("서울 성동구 성수일로 1").jibunAddress("서울 성동구 성수동 1가 1")
                        .latitude(37.5447).longitude(127.0558).rawData("{}").build()));

        Bakery b2 = bakeryRepository.findById(id2).orElseGet(() ->
                bakeryRepository.save(Bakery.builder()
                        .id(id2).name("연남동 베이커리")
                        .roadAddress("서울 마포구 연남로 1").jibunAddress("서울 마포구 연남동 1")
                        .latitude(37.5617).longitude(126.9228).rawData("{}").build()));

        Bakery b3 = bakeryRepository.findById(id3).orElseGet(() ->
                bakeryRepository.save(Bakery.builder()
                        .id(id3).name("망원동 빵집")
                        .roadAddress("서울 마포구 망원로 1").jibunAddress("서울 마포구 망원동 1")
                        .latitude(37.5554).longitude(126.9105).rawData("{}").build()));

        return List.of(b1, b2, b3);
    }

    private void createTestRoutes(User user, List<Bakery> bakeries) {
        Route route1 = routeRepository.save(Route.builder()
                .ownerUser(user).title("성수동 빵집 투어").isPublic(true).build());
        routeBakeryRepository.saveAll(List.of(
                RouteBakery.builder().route(route1).bakery(bakeries.get(0)).sequence(1).build(),
                RouteBakery.builder().route(route1).bakery(bakeries.get(1)).sequence(2).build()
        ));

        Route route2 = routeRepository.save(Route.builder()
                .ownerUser(user).title("마포구 빵집 코스").isPublic(false).build());
        routeBakeryRepository.saveAll(List.of(
                RouteBakery.builder().route(route2).bakery(bakeries.get(1)).sequence(1).build(),
                RouteBakery.builder().route(route2).bakery(bakeries.get(2)).sequence(2).build()
        ));

        Route route3 = routeRepository.save(Route.builder()
                .ownerUser(user).title("서울 빵집 전체 투어").isPublic(true).build());
        routeBakeryRepository.saveAll(List.of(
                RouteBakery.builder().route(route3).bakery(bakeries.get(0)).sequence(1).build(),
                RouteBakery.builder().route(route3).bakery(bakeries.get(1)).sequence(2).build(),
                RouteBakery.builder().route(route3).bakery(bakeries.get(2)).sequence(3).build()
        ));
    }
}
