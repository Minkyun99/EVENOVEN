from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import requests

from schemas import LocationFilter, TransportMode
from ranking_utils import (
    estimate_transit_time_minutes,
    estimate_walk_time_minutes,
    haversine_distance_km,
)

try:
    from subway_route_planner import optimize_transit_bakery_route
    _SUBWAY_PLANNER_AVAILABLE = True
except ImportError:
    optimize_transit_bakery_route = None
    _SUBWAY_PLANNER_AVAILABLE = False

logger = logging.getLogger("evenoven.ai.route_planner_module")


@dataclass(frozen=True)
class RoutePolicy:
    walk_leg_limit_min: float = 20.0
    transit_leg_limit_min: float = 30.0
    transit_walk_limit_min: float = 18.0
    car_leg_limit_min: float = 30.0
    stay_minutes_per_stop: float = 18.0
    max_results: int = 8
    score_key: str = "final_score"
    kakao_timeout_sec: float = 2.5
    use_kakao_route_api: bool = True
    use_cache: bool = True


DEFAULT_ROUTE_POLICY = RoutePolicy()


@dataclass
class TravelEstimate:
    total_minutes: float
    walk_minutes: float = 0.0
    transfer_count: int = 0
    distance_m: float = 0.0
    mode: str = ""
    source: str = "fallback"
    success: bool = False
    raw: Optional[Dict[str, Any]] = None


_TRAVEL_CACHE: Dict[str, TravelEstimate] = {}
KAKAO_REST_API_KEY = (os.getenv("KAKAO_REST_API_KEY") or "").strip()
KAKAO_MOBILITY_API_KEY = (os.getenv("KAKAO_MOBILITY_API_KEY") or KAKAO_REST_API_KEY).strip()
KAKAO_CAR_DIRECTIONS_URL = (
    os.getenv("KAKAO_CAR_DIRECTIONS_URL") or "https://apis-navi.kakaomobility.com/v1/directions"
).strip()
KAKAO_WALK_DIRECTIONS_URL = (os.getenv("KAKAO_WALK_DIRECTIONS_URL") or "").strip()
KAKAO_TRANSIT_DIRECTIONS_URL = (os.getenv("KAKAO_TRANSIT_DIRECTIONS_URL") or "").strip()


def resolve_subway_json_path() -> Optional[str]:
    env_path = (os.getenv("SUBWAY_TRANSFER_JSON_PATH") or "").strip()
    if env_path and os.path.exists(env_path):
        return env_path

    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(base_dir, "subway_transfer_grouped.json"),
        os.path.join(base_dir, "data", "subway_transfer_grouped.json"),
    ]

    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None"):
            return default
        return float(value)
    except Exception:
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, "", "None"):
            return default
        return int(float(value))
    except Exception:
        return default


def extract_bakery_lat_lon(bakery: Dict[str, Any]) -> Tuple[float, float]:
    lat = safe_float(
        bakery.get("latitude", bakery.get("lat", bakery.get("y"))),
        0.0,
    )
    lon = safe_float(
        bakery.get("longitude", bakery.get("lng", bakery.get("lon", bakery.get("x")))),
        0.0,
    )
    return lat, lon


def _extract_bakery_name(bakery: Dict[str, Any], default: str = "출발지") -> str:
    return str(
        bakery.get("name")
        or bakery.get("bakery_name")
        or bakery.get("slug_en")
        or bakery.get("slug")
        or default
    ).strip()


def get_start_point_from_loc_filter(
    loc_filter: Optional[LocationFilter],
) -> Tuple[Optional[float], Optional[float]]:
    if not loc_filter:
        return None, None
    lat = getattr(loc_filter, "lat", None)
    lon = getattr(loc_filter, "lon", None)
    if lat is None or lon is None:
        return None, None
    try:
        return float(lat), float(lon)
    except Exception:
        return None, None


def _cache_key(
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    transport_mode: TransportMode,
) -> str:
    return f"{round(from_lat, 5)}:{round(from_lon, 5)}->{round(to_lat, 5)}:{round(to_lon, 5)}:{getattr(transport_mode, 'value', transport_mode)}"


def _build_kakao_headers() -> Dict[str, str]:
    if not KAKAO_MOBILITY_API_KEY:
        return {}
    return {
        "Authorization": f"KakaoAK {KAKAO_MOBILITY_API_KEY}",
        "Content-Type": "application/json",
    }


def _estimate_fallback(
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    transport_mode: TransportMode,
) -> TravelEstimate:
    dist_km = haversine_distance_km(from_lat, from_lon, to_lat, to_lon)
    distance_m = dist_km * 1000.0

    if transport_mode == TransportMode.WALK:
        total = float(estimate_walk_time_minutes(dist_km))
        return TravelEstimate(
            total_minutes=total,
            walk_minutes=total,
            transfer_count=0,
            distance_m=distance_m,
            mode="walk",
            source="fallback",
            success=False,
        )

    if transport_mode == TransportMode.CAR:
        total = max(4.0, dist_km * 3.5)
        return TravelEstimate(
            total_minutes=total,
            walk_minutes=0.0,
            transfer_count=0,
            distance_m=distance_m,
            mode="car",
            source="fallback",
            success=False,
        )

    if transport_mode == TransportMode.BUS:
        total = float(estimate_transit_time_minutes(dist_km, TransportMode.BUS))
        return TravelEstimate(
            total_minutes=total,
            walk_minutes=max(3.0, total * 0.20),
            transfer_count=max(0, int(round(dist_km / 6.0)) - 1),
            distance_m=distance_m,
            mode="bus",
            source="fallback",
            success=False,
        )

    if transport_mode == TransportMode.SUBWAY:
        total = float(estimate_transit_time_minutes(dist_km, TransportMode.SUBWAY))
        return TravelEstimate(
            total_minutes=total,
            walk_minutes=max(4.0, total * 0.18),
            transfer_count=max(0, int(round(dist_km / 10.0)) - 1),
            distance_m=distance_m,
            mode="subway",
            source="fallback",
            success=False,
        )

    total = float(estimate_transit_time_minutes(dist_km, TransportMode.TRANSIT_MIXED))
    return TravelEstimate(
        total_minutes=total,
        walk_minutes=max(4.0, total * 0.20),
        transfer_count=max(0, int(round(dist_km / 7.0)) - 1),
        distance_m=distance_m,
        mode="transit_mixed",
        source="fallback",
        success=False,
    )


def _parse_common_kakao_route(data: Dict[str, Any], default_mode: str) -> Optional[TravelEstimate]:
    routes = data.get("routes") or data.get("route") or []
    if isinstance(routes, dict):
        routes = [routes]
    if not routes:
        return None

    route = routes[0] or {}
    summary = route.get("summary") or route.get("info") or route.get("result_info") or {}

    duration_sec = safe_float(summary.get("duration"), 0.0)
    distance_m = safe_float(summary.get("distance"), 0.0)
    if duration_sec <= 0:
        duration_sec = safe_float(summary.get("time"), 0.0)
    if distance_m <= 0:
        distance_m = safe_float(summary.get("length"), 0.0)

    sections = route.get("sections") or route.get("paths") or []
    walk_distance_m = 0.0
    transfer_count = 0
    for section in sections:
        walk_distance_m += safe_float(section.get("walking_distance"), 0.0)
        transfer_count += safe_int(section.get("transfer_count"), 0)

    walk_minutes = 0.0
    if walk_distance_m > 0:
        walk_minutes = (walk_distance_m / 1000.0 / 4.0) * 60.0

    if duration_sec <= 0 and route.get("summary"):
        return None

    if duration_sec <= 0:
        return None

    return TravelEstimate(
        total_minutes=max(1.0, duration_sec / 60.0),
        walk_minutes=max(0.0, walk_minutes),
        transfer_count=max(0, transfer_count),
        distance_m=max(0.0, distance_m),
        mode=default_mode,
        source="kakao",
        success=True,
        raw=data,
    )


def _call_kakao_car_route(
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    timeout_sec: float,
) -> Optional[TravelEstimate]:
    headers = _build_kakao_headers()
    if not headers or not KAKAO_CAR_DIRECTIONS_URL:
        return None

    params = {
        "origin": f"{from_lon},{from_lat}",
        "destination": f"{to_lon},{to_lat}",
        "priority": "RECOMMEND",
    }

    try:
        resp = requests.get(
            KAKAO_CAR_DIRECTIONS_URL,
            headers=headers,
            params=params,
            timeout=timeout_sec,
        )
        resp.raise_for_status()
        return _parse_common_kakao_route(resp.json(), default_mode="car")
    except Exception:
        logger.warning("[RoutePlanner] kakao car route failed", exc_info=True)
        return None


def _call_kakao_generic_route(
    url: str,
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    timeout_sec: float,
    default_mode: str,
) -> Optional[TravelEstimate]:
    headers = _build_kakao_headers()
    if not headers or not url:
        return None

    payload = {
        "origin": {"x": from_lon, "y": from_lat},
        "destination": {"x": to_lon, "y": to_lat},
    }

    try:
        resp = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=timeout_sec,
        )
        resp.raise_for_status()
        return _parse_common_kakao_route(resp.json(), default_mode=default_mode)
    except Exception:
        logger.warning("[RoutePlanner] kakao generic route failed | mode=%s", default_mode, exc_info=True)
        return None


def estimate_pair_travel(
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    transport_mode: TransportMode,
    policy: RoutePolicy = DEFAULT_ROUTE_POLICY,
) -> TravelEstimate:
    if from_lat == 0.0 or from_lon == 0.0 or to_lat == 0.0 or to_lon == 0.0:
        return _estimate_fallback(from_lat, from_lon, to_lat, to_lon, transport_mode)

    cache_key = _cache_key(from_lat, from_lon, to_lat, to_lon, transport_mode)
    if policy.use_cache and cache_key in _TRAVEL_CACHE:
        return _TRAVEL_CACHE[cache_key]

    fallback = _estimate_fallback(from_lat, from_lon, to_lat, to_lon, transport_mode)
    estimate: Optional[TravelEstimate] = None

    if policy.use_kakao_route_api:
        if transport_mode == TransportMode.CAR:
            estimate = _call_kakao_car_route(from_lat, from_lon, to_lat, to_lon, policy.kakao_timeout_sec)
        elif transport_mode == TransportMode.WALK and KAKAO_WALK_DIRECTIONS_URL:
            estimate = _call_kakao_generic_route(
                KAKAO_WALK_DIRECTIONS_URL,
                from_lat,
                from_lon,
                to_lat,
                to_lon,
                policy.kakao_timeout_sec,
                default_mode="walk",
            )
        elif transport_mode in (TransportMode.BUS, TransportMode.SUBWAY, TransportMode.TRANSIT_MIXED) and KAKAO_TRANSIT_DIRECTIONS_URL:
            estimate = _call_kakao_generic_route(
                KAKAO_TRANSIT_DIRECTIONS_URL,
                from_lat,
                from_lon,
                to_lat,
                to_lon,
                policy.kakao_timeout_sec,
                default_mode=getattr(transport_mode, 'value', 'transit_mixed'),
            )

    final_estimate = estimate or fallback
    if policy.use_cache:
        _TRAVEL_CACHE[cache_key] = final_estimate
    return final_estimate


def estimate_pair_cost_minutes(
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    transport_mode: TransportMode,
) -> float:
    return estimate_pair_travel(
        from_lat=from_lat,
        from_lon=from_lon,
        to_lat=to_lat,
        to_lon=to_lon,
        transport_mode=transport_mode,
        policy=DEFAULT_ROUTE_POLICY,
    ).total_minutes


def get_leg_limit_minutes(
    transport_mode: TransportMode,
    policy: RoutePolicy,
) -> float:
    if transport_mode == TransportMode.WALK:
        return policy.walk_leg_limit_min
    if transport_mode == TransportMode.CAR:
        return policy.car_leg_limit_min
    return policy.transit_leg_limit_min


def sort_by_score_desc(
    bakeries: List[Dict[str, Any]],
    score_key: str,
) -> List[Dict[str, Any]]:
    return sorted(
        bakeries,
        key=lambda b: (
            -safe_float(b.get(score_key), 0.0),
            -safe_float(b.get("review_count"), 0.0),
        ),
    )


def _direction_penalty(
    prev_lat: float,
    prev_lon: float,
    cur_lat: float,
    cur_lon: float,
    next_lat: float,
    next_lon: float,
) -> float:
    v1_lat = cur_lat - prev_lat
    v1_lon = cur_lon - prev_lon
    v2_lat = next_lat - cur_lat
    v2_lon = next_lon - cur_lon

    dot = (v1_lat * v2_lat) + (v1_lon * v2_lon)
    return 8.0 if dot < 0 else 0.0


def _apply_route_leg_meta(
    bakery: Dict[str, Any],
    estimate: TravelEstimate,
    transport_mode: TransportMode,
    index: Optional[int] = None,
    from_name: Optional[str] = None,
    from_lat: Optional[float] = None,
    from_lon: Optional[float] = None,
) -> Dict[str, Any]:
    if index is not None:
        bakery["_route_order"] = index
    bakery["_route_transport_mode"] = (
        transport_mode.value if hasattr(transport_mode, "value") else str(transport_mode)
    )
    bakery["_route_travel_min"] = round(float(estimate.total_minutes), 1)
    bakery["_route_walk_min"] = round(float(estimate.walk_minutes), 1)
    bakery["_route_transfer_count"] = int(estimate.transfer_count)
    bakery["_route_distance_m"] = int(round(float(estimate.distance_m)))
    bakery["_route_source"] = estimate.source
    bakery["_route_mode"] = estimate.mode
    bakery.setdefault("_route_subway_path", [])

    if from_name:
        bakery["_route_from_name"] = from_name
    if from_lat is not None and from_lon is not None:
        bakery["_route_from_lat"] = round(float(from_lat), 6)
        bakery["_route_from_lon"] = round(float(from_lon), 6)
    return bakery


def attach_route_meta_from_steps(
    ordered: List[Dict[str, Any]],
    route_steps: List[Any],
    transport_mode: TransportMode,
) -> List[Dict[str, Any]]:
    step_map = {id(step.bakery): step for step in route_steps}

    for index, bakery in enumerate(ordered, start=1):
        bakery["_route_order"] = index
        bakery["_route_transport_mode"] = (
            transport_mode.value if hasattr(transport_mode, "value") else str(transport_mode)
        )

        step = step_map.get(id(bakery))
        if not step:
            bakery.setdefault("_route_travel_min", 0.0)
            bakery.setdefault("_route_walk_min", 0.0)
            bakery.setdefault("_route_transfer_count", 0)
            bakery.setdefault("_route_subway_path", [])
            bakery.setdefault("_route_source", "subway_graph")
            continue

        bakery["_route_travel_min"] = round(float(step.travel_from_prev_min), 1)
        bakery["_route_walk_min"] = round(float(step.walk_to_bakery_min), 1)
        bakery["_route_transfer_count"] = int(step.transfer_count)
        bakery["_route_subway_path"] = step.subway_path or []
        bakery["_route_arrival_time_min"] = round(float(step.arrival_time_min), 1)
        bakery["_route_source"] = "subway_graph"
        bakery["_route_mode"] = transport_mode.value if hasattr(transport_mode, 'value') else str(transport_mode)

        if step.subway_path:
            bakery["_nearest_station_name"] = step.subway_path[-1]

    return ordered


def attach_route_meta_greedy(
    ordered: List[Dict[str, Any]],
    transport_mode: TransportMode,
    policy: RoutePolicy,
) -> List[Dict[str, Any]]:
    current_time = 0.0

    for index, bakery in enumerate(ordered, start=1):
        travel = safe_float(bakery.get("_route_travel_min"), 0.0)
        bakery["_route_order"] = index
        bakery["_route_transport_mode"] = (
            transport_mode.value if hasattr(transport_mode, "value") else str(transport_mode)
        )
        bakery["_route_walk_min"] = round(safe_float(bakery.get("_route_walk_min"), 0.0), 1)
        bakery["_route_transfer_count"] = int(safe_float(bakery.get("_route_transfer_count"), 0.0))
        bakery["_route_subway_path"] = bakery.get("_route_subway_path") or []
        bakery.setdefault("_route_source", "kakao" if bakery.get("_route_source") == "kakao" else "fallback")

        current_time += travel
        bakery["_route_arrival_time_min"] = round(current_time, 1)
        current_time += policy.stay_minutes_per_stop

    return ordered


def plan_coordinate_route(
    bakeries: List[Dict[str, Any]],
    transport_mode: TransportMode,
    *,
    start_lat: Optional[float],
    start_lon: Optional[float],
    policy: RoutePolicy,
) -> List[Dict[str, Any]]:
    if len(bakeries) <= 1:
        single = [dict(x) for x in bakeries]
        if single:
            single[0].setdefault("_route_order", 1)
            single[0].setdefault("_route_travel_min", 0.0)
            single[0].setdefault("_route_walk_min", 0.0)
            single[0].setdefault("_route_transfer_count", 0)
            single[0].setdefault("_route_distance_m", 0)
            single[0].setdefault("_route_source", "none")
            single[0].setdefault("_route_subway_path", [])
            single[0].setdefault("_route_transport_mode", getattr(transport_mode, 'value', str(transport_mode)))
        return single

    leg_limit = get_leg_limit_minutes(transport_mode, policy)

    valid: List[Dict[str, Any]] = []
    invalid: List[Dict[str, Any]] = []

    for b in bakeries:
        lat, lon = extract_bakery_lat_lon(b)
        item = dict(b)
        if lat == 0.0 and lon == 0.0:
            invalid.append(item)
        else:
            valid.append(item)

    if not valid:
        return list(bakeries)[: policy.max_results]

    remaining = sort_by_score_desc(valid, policy.score_key)
    ordered: List[Dict[str, Any]] = []
    prev_point: Optional[Tuple[float, float]] = None
    prev_name: str = "출발지"

    if start_lat is not None and start_lon is not None:
        best_idx = None
        best_cost = float("inf")

        for idx, bakery in enumerate(remaining):
            lat, lon = extract_bakery_lat_lon(bakery)
            estimate = estimate_pair_travel(start_lat, start_lon, lat, lon, transport_mode, policy)
            if estimate.total_minutes <= leg_limit and estimate.total_minutes < best_cost:
                best_idx = idx
                best_cost = estimate.total_minutes

        if best_idx is None:
            best_idx = 0

        first = remaining.pop(best_idx)
        first_lat, first_lon = extract_bakery_lat_lon(first)
        estimate = estimate_pair_travel(start_lat, start_lon, first_lat, first_lon, transport_mode, policy)
        _apply_route_leg_meta(first, estimate, transport_mode, from_name=prev_name, from_lat=start_lat, from_lon=start_lon)
        ordered.append(first)
        prev_point = (start_lat, start_lon)
        prev_name = _extract_bakery_name(first)
    else:
        first = remaining.pop(0)
        _apply_route_leg_meta(
            first,
            TravelEstimate(total_minutes=0.0, walk_minutes=0.0, transfer_count=0, distance_m=0.0, mode=getattr(transport_mode, 'value', str(transport_mode)), source="none", success=True),
            transport_mode,
            from_name="출발지",
        )
        ordered.append(first)
        first_lat, first_lon = extract_bakery_lat_lon(first)
        prev_point = (first_lat, first_lon)
        prev_name = _extract_bakery_name(first)

    while remaining and len(ordered) < policy.max_results:
        last = ordered[-1]
        last_lat, last_lon = extract_bakery_lat_lon(last)

        best_idx = None
        best_cost = float("inf")

        for idx, bakery in enumerate(remaining):
            lat, lon = extract_bakery_lat_lon(bakery)
            estimate = estimate_pair_travel(last_lat, last_lon, lat, lon, transport_mode, policy)
            base_cost = estimate.total_minutes

            if base_cost > leg_limit:
                continue

            direction_penalty = 0.0
            if prev_point is not None:
                direction_penalty = _direction_penalty(
                    prev_point[0],
                    prev_point[1],
                    last_lat,
                    last_lon,
                    lat,
                    lon,
                )

            score_bonus = safe_float(bakery.get(policy.score_key), 0.0) * 0.15
            adjusted = base_cost + direction_penalty - score_bonus

            if adjusted < best_cost:
                best_idx = idx
                best_cost = adjusted

        if best_idx is None:
            break

        chosen = remaining.pop(best_idx)
        chosen_lat, chosen_lon = extract_bakery_lat_lon(chosen)
        estimate = estimate_pair_travel(last_lat, last_lon, chosen_lat, chosen_lon, transport_mode, policy)
        _apply_route_leg_meta(chosen, estimate, transport_mode, from_name=_extract_bakery_name(last), from_lat=last_lat, from_lon=last_lon)
        ordered.append(chosen)

        prev_point = (last_lat, last_lon)

    if invalid and len(ordered) < policy.max_results:
        for item in invalid[: policy.max_results - len(ordered)]:
            item.setdefault("_route_travel_min", 0.0)
            item.setdefault("_route_walk_min", 0.0)
            item.setdefault("_route_transfer_count", 0)
            item.setdefault("_route_distance_m", 0)
            item.setdefault("_route_source", "none")
            item.setdefault("_route_subway_path", [])
            ordered.append(item)

    return attach_route_meta_greedy(ordered, transport_mode, policy)


def plan_transit_route_with_graph(
    bakeries: List[Dict[str, Any]],
    *,
    start_lat: Optional[float],
    start_lon: Optional[float],
    subway_json_path: str,
    policy: RoutePolicy,
) -> Optional[List[Dict[str, Any]]]:
    if not _SUBWAY_PLANNER_AVAILABLE or optimize_transit_bakery_route is None:
        return None

    try:
        ordered, route_steps = optimize_transit_bakery_route(
            ranked_bakeries=bakeries,
            subway_json_path=subway_json_path,
            start_lat=start_lat,
            start_lng=start_lon,
            score_key=policy.score_key,
            max_walk_min=policy.transit_walk_limit_min,
            max_leg_min=policy.transit_leg_limit_min,
            max_results=policy.max_results,
        )
        ordered = attach_route_meta_from_steps(
            ordered=ordered,
            route_steps=route_steps,
            transport_mode=TransportMode.TRANSIT_MIXED,
        )
        return ordered
    except Exception:
        logger.warning("[RoutePlanner] 대중교통 그래프 라우팅 실패", exc_info=True)
        return None


def plan_bakery_route(
    bakeries: List[Dict[str, Any]],
    transport_mode: TransportMode,
    *,
    loc_filter: Optional[LocationFilter] = None,
    subway_json_path: Optional[str] = None,
    policy: RoutePolicy = DEFAULT_ROUTE_POLICY,
) -> List[Dict[str, Any]]:
    if not bakeries:
        return []

    ranked = sort_by_score_desc(list(bakeries), policy.score_key)
    start_lat, start_lon = get_start_point_from_loc_filter(loc_filter)

    if transport_mode in (TransportMode.SUBWAY, TransportMode.BUS, TransportMode.TRANSIT_MIXED):
        subway_json = subway_json_path or resolve_subway_json_path()
        if subway_json:
            graph_routed = plan_transit_route_with_graph(
                ranked,
                start_lat=start_lat,
                start_lon=start_lon,
                subway_json_path=subway_json,
                policy=policy,
            )
            if graph_routed:
                return graph_routed[: policy.max_results]

        return plan_coordinate_route(
            ranked,
            TransportMode.TRANSIT_MIXED,
            start_lat=start_lat,
            start_lon=start_lon,
            policy=policy,
        )[: policy.max_results]

    return plan_coordinate_route(
        ranked,
        transport_mode,
        start_lat=start_lat,
        start_lon=start_lon,
        policy=policy,
    )[: policy.max_results]
