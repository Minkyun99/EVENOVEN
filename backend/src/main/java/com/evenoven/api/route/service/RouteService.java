package com.evenoven.api.route.service;

import com.evenoven.api.bakery.dto.response.BakerySummaryResponse;
import com.evenoven.api.bakery.entity.Bakery;
import com.evenoven.api.bakery.repository.BakeryRepository;
import com.evenoven.api.global.error.ErrorCode;
import com.evenoven.api.global.exception.CustomException;
import com.evenoven.api.route.dto.request.RouteRequest;
import com.evenoven.api.route.dto.response.RouteResponse;
import com.evenoven.api.route.entity.Route;
import com.evenoven.api.route.entity.RouteBakery;
import com.evenoven.api.route.repository.RouteBakeryRepository;
import com.evenoven.api.route.repository.RouteRepository;
import com.evenoven.api.user.entity.User;
import com.evenoven.api.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class RouteService {

    private final RouteRepository routeRepository;
    private final RouteBakeryRepository routeBakeryRepository;
    private final BakeryRepository bakeryRepository;
    private final UserRepository userRepository;

    @Transactional
    public RouteResponse createRoute(Long userId, RouteRequest request) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));

        Route route = Route.builder()
                .ownerUser(user)
                .title(request.title())
                .isPublic(request.isPublic())
                .build();
        routeRepository.save(route);

        List<RouteBakery> routeBakeries = buildRouteBakeries(route, request.bakeryIds());
        routeBakeryRepository.saveAll(routeBakeries);

        List<BakerySummaryResponse> bakeries = routeBakeries.stream()
                .map(rb -> BakerySummaryResponse.from(rb.getBakery()))
                .toList();
        return toResponse(route, bakeries);
    }

    public RouteResponse getRouteDetail(Long routeId) {
        Route route = routeRepository.findById(routeId)
                .orElseThrow(() -> new CustomException(ErrorCode.ROUTE_NOT_FOUND));

        List<BakerySummaryResponse> bakeries = routeBakeryRepository.findByRoute_IdOrderBySequenceAsc(routeId)
                .stream()
                .map(rb -> BakerySummaryResponse.from(rb.getBakery()))
                .toList();

        return toResponse(route, bakeries);
    }

    @Transactional
    public RouteResponse updateRoute(Long userId, Long routeId, RouteRequest request) {
        Route route = routeRepository.findById(routeId)
                .orElseThrow(() -> new CustomException(ErrorCode.ROUTE_NOT_FOUND));

        if (!route.getOwnerUser().getId().equals(userId)) {
            throw new CustomException(ErrorCode.ROUTE_FORBIDDEN);
        }

        route.update(request.title(), request.isPublic());

        routeBakeryRepository.deleteAllByRoute_Id(routeId);
        List<RouteBakery> routeBakeries = buildRouteBakeries(route, request.bakeryIds());
        routeBakeryRepository.saveAll(routeBakeries);

        List<BakerySummaryResponse> bakeries = routeBakeries.stream()
                .map(rb -> BakerySummaryResponse.from(rb.getBakery()))
                .toList();
        return toResponse(route, bakeries);
    }

    @Transactional
    public void deleteRoute(Long userId, Long routeId) {
        Route route = routeRepository.findById(routeId)
                .orElseThrow(() -> new CustomException(ErrorCode.ROUTE_NOT_FOUND));

        if (!route.getOwnerUser().getId().equals(userId)) {
            throw new CustomException(ErrorCode.ROUTE_FORBIDDEN);
        }

        routeBakeryRepository.deleteAllByRoute_Id(routeId);
        routeRepository.delete(route);
    }

    private List<RouteBakery> buildRouteBakeries(Route route, List<UUID> bakeryIds) {
        List<RouteBakery> result = new ArrayList<>();
        for (int i = 0; i < bakeryIds.size(); i++) {
            Bakery bakery = bakeryRepository.findById(bakeryIds.get(i))
                    .orElseThrow(() -> new CustomException(ErrorCode.BAKERY_NOT_FOUND));
            result.add(RouteBakery.builder()
                    .route(route)
                    .bakery(bakery)
                    .sequence(i + 1)
                    .build());
        }
        return result;
    }

    private RouteResponse toResponse(Route route, List<BakerySummaryResponse> bakeries) {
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
}
