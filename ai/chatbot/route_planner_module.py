from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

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
    walk_leg_limit_min: float = 15.0
    transit_leg_limit_min: float = 15.0
    transit_walk_limit_min: float = 15.0
    car_leg_limit_min: float = 20.0
    stay_minutes_per_stop: float = 18.0
    max_results: int = 4
    score_key: str = "final_score"


DEFAULT_ROUTE_POLICY = RoutePolicy()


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


def estimate_pair_cost_minutes(
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
    transport_mode: TransportMode,
) -> float:
    dist_km = haversine_distance_km(from_lat, from_lon, to_lat, to_lon)

    if transport_mode == TransportMode.WALK:
        return estimate_walk_time_minutes(dist_km)

    if transport_mode == TransportMode.CAR:
        return max(4.0, dist_km * 3.5)

    if transport_mode == TransportMode.BUS:
        return estimate_transit_time_minutes(dist_km, TransportMode.BUS)

    if transport_mode == TransportMode.SUBWAY:
        return estimate_transit_time_minutes(dist_km, TransportMode.SUBWAY)

    return estimate_transit_time_minutes(dist_km, TransportMode.TRANSIT_MIXED)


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
            continue

        bakery["_route_travel_min"] = round(float(step.travel_from_prev_min), 1)
        bakery["_route_walk_min"] = round(float(step.walk_to_bakery_min), 1)
        bakery["_route_transfer_count"] = int(step.transfer_count)
        bakery["_route_subway_path"] = step.subway_path or []
        bakery["_route_arrival_time_min"] = round(float(step.arrival_time_min), 1)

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
        return list(bakeries)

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

    if start_lat is not None and start_lon is not None:
        best_idx = None
        best_cost = float("inf")

        for idx, bakery in enumerate(remaining):
            lat, lon = extract_bakery_lat_lon(bakery)
            cost = estimate_pair_cost_minutes(start_lat, start_lon, lat, lon, transport_mode)
            if cost <= leg_limit and cost < best_cost:
                best_idx = idx
                best_cost = cost

        if best_idx is None:
            best_idx = 0
            best_cost = 0.0

        first = remaining.pop(best_idx)
        first["_route_travel_min"] = round(best_cost, 1)
        first["_route_walk_min"] = round(best_cost, 1) if transport_mode == TransportMode.WALK else 0.0
        first["_route_transfer_count"] = 0
        first["_route_subway_path"] = []
        ordered.append(first)
        prev_point = (start_lat, start_lon)
    else:
        first = remaining.pop(0)
        first["_route_travel_min"] = 0.0
        first["_route_walk_min"] = 0.0
        first["_route_transfer_count"] = 0
        first["_route_subway_path"] = []
        ordered.append(first)

    while remaining and len(ordered) < policy.max_results:
        last = ordered[-1]
        last_lat, last_lon = extract_bakery_lat_lon(last)

        best_idx = None
        best_cost = float("inf")

        for idx, bakery in enumerate(remaining):
            lat, lon = extract_bakery_lat_lon(bakery)
            base_cost = estimate_pair_cost_minutes(last_lat, last_lon, lat, lon, transport_mode)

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
        real_cost = estimate_pair_cost_minutes(last_lat, last_lon, chosen_lat, chosen_lon, transport_mode)

        chosen["_route_travel_min"] = round(real_cost, 1)
        chosen["_route_walk_min"] = round(real_cost, 1) if transport_mode == TransportMode.WALK else 0.0
        chosen["_route_transfer_count"] = 0
        chosen["_route_subway_path"] = []
        ordered.append(chosen)

        prev_point = (last_lat, last_lon)

    if invalid and len(ordered) < policy.max_results:
        ordered.extend(invalid[: policy.max_results - len(ordered)])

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