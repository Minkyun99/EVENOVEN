from __future__ import annotations

import heapq
import json
import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("evenoven.ai.subway_route_planner")

AVG_STATION_TRAVEL_MIN = 3.0
TRANSFER_PENALTY_MIN = 6.0
BACKTRACK_PENALTY_MIN = 8.0
MAX_WALK_TO_STATION_MIN = 18.0


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None"):
            return default
        return float(v)
    except Exception:
        return default


def _extract_lat_lon(bakery: Dict[str, Any]) -> Tuple[float, float]:
    lat = _safe_float(bakery.get("latitude", bakery.get("lat", bakery.get("y"))), 0.0)
    lng = _safe_float(bakery.get("longitude", bakery.get("lng", bakery.get("lon", bakery.get("x")))), 0.0)
    return lat, lng


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return r * c


def _walk_minutes(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    km = _haversine_km(lat1, lng1, lat2, lng2)
    return km * 12.5


@dataclass
class SubwayNode:
    node_id: str
    station_name: str
    line: str
    lat: float
    lng: float
    seq: int
    is_operational: bool = True


@dataclass
class SubwayEdge:
    to_node_id: str
    cost_min: float
    is_transfer: bool = False


@dataclass
class BakeryStationMapping:
    bakery: Dict[str, Any]
    station_node_id: str
    walk_minutes: float


@dataclass
class RouteStep:
    bakery: Dict[str, Any]
    arrival_time_min: float
    travel_from_prev_min: float
    walk_to_bakery_min: float
    subway_path: List[str] = field(default_factory=list)
    transfer_count: int = 0


class SubwayGraph:
    def __init__(self, json_path: str):
        self.nodes: Dict[str, SubwayNode] = {}
        self.adj: Dict[str, List[SubwayEdge]] = {}
        self._load(json_path)

    def _node_id(self, line: str, station_name: str) -> str:
        return f"{line}::{station_name}"

    def _add_node(self, node: SubwayNode):
        self.nodes[node.node_id] = node
        self.adj.setdefault(node.node_id, [])

    def _add_edge(self, from_nid: str, to_nid: str, cost_min: float, is_transfer: bool = False):
        self.adj.setdefault(from_nid, []).append(
            SubwayEdge(to_node_id=to_nid, cost_min=cost_min, is_transfer=is_transfer)
        )
        self.adj.setdefault(to_nid, []).append(
            SubwayEdge(to_node_id=from_nid, cost_min=cost_min, is_transfer=is_transfer)
        )

    def _load(self, json_path: str):
        path = Path(json_path)
        if not path.exists():
            logger.warning("[SubwayGraph] JSON 파일 없음: %s", json_path)
            return

        with open(path, "r", encoding="utf-8") as f:
            data: Dict[str, List[Dict[str, Any]]] = json.load(f)

        for line, stations in data.items():
            prev_node_id: Optional[str] = None
            for seq, s in enumerate(stations):
                if not s.get("is_operational", True):
                    continue

                nid = self._node_id(line, s["station_name"])
                node = SubwayNode(
                    node_id=nid,
                    station_name=s["station_name"],
                    line=line,
                    lat=_safe_float(s.get("lat"), 0.0),
                    lng=_safe_float(s.get("lng"), 0.0),
                    seq=seq,
                    is_operational=True,
                )
                self._add_node(node)

                if prev_node_id:
                    self._add_edge(prev_node_id, nid, AVG_STATION_TRAVEL_MIN)

                prev_node_id = nid

        for line, stations in data.items():
            for s in stations:
                if not s.get("is_operational", True):
                    continue

                src_nid = self._node_id(line, s["station_name"])
                if src_nid not in self.nodes:
                    continue

                for transfer_line in (s.get("available_transfers") or []):
                    dst_nid = self._node_id(transfer_line, s["station_name"])
                    if dst_nid in self.nodes:
                        existing = {e.to_node_id for e in self.adj[src_nid] if e.is_transfer}
                        if dst_nid not in existing:
                            self._add_edge(src_nid, dst_nid, TRANSFER_PENALTY_MIN, is_transfer=True)

        logger.info(
            "[SubwayGraph] 로드 완료: 노드 %s개, 엣지 %s개",
            len(self.nodes),
            sum(len(v) for v in self.adj.values()) // 2,
        )

    def dijkstra(self, src_node_id: str, dst_node_id: str) -> Tuple[float, List[str]]:
        if src_node_id not in self.nodes or dst_node_id not in self.nodes:
            return float("inf"), []

        if src_node_id == dst_node_id:
            return 0.0, [src_node_id]

        dist: Dict[str, float] = {src_node_id: 0.0}
        prev: Dict[str, Optional[str]] = {src_node_id: None}
        heap: List[Tuple[float, str]] = [(0.0, src_node_id)]

        while heap:
            cost, nid = heapq.heappop(heap)
            if cost > dist.get(nid, float("inf")):
                continue
            if nid == dst_node_id:
                break

            for edge in self.adj.get(nid, []):
                new_cost = cost + edge.cost_min
                if new_cost < dist.get(edge.to_node_id, float("inf")):
                    dist[edge.to_node_id] = new_cost
                    prev[edge.to_node_id] = nid
                    heapq.heappush(heap, (new_cost, edge.to_node_id))

        if dst_node_id not in dist:
            return float("inf"), []

        path: List[str] = []
        cur: Optional[str] = dst_node_id
        while cur is not None:
            path.append(cur)
            cur = prev.get(cur)
        path.reverse()

        return dist[dst_node_id], path

    def nearest_node(
        self,
        lat: float,
        lng: float,
        max_walk_min: float = MAX_WALK_TO_STATION_MIN,
    ) -> Optional[Tuple[str, float]]:
        best_nid: Optional[str] = None
        best_min = float("inf")

        for nid, node in self.nodes.items():
            if not node.is_operational:
                continue
            wm = _walk_minutes(lat, lng, node.lat, node.lng)
            if wm < best_min:
                best_min = wm
                best_nid = nid

        if best_nid is None or best_min > max_walk_min:
            return None
        return best_nid, best_min

    def count_transfers(self, path: List[str]) -> int:
        if len(path) <= 1:
            return 0

        transfers = 0
        for i in range(1, len(path)):
            prev_node = self.nodes.get(path[i - 1])
            cur_node = self.nodes.get(path[i])
            if prev_node and cur_node and prev_node.line != cur_node.line:
                transfers += 1
        return transfers

    def path_to_station_names(self, path: List[str]) -> List[str]:
        names: List[str] = []
        for nid in path:
            node = self.nodes.get(nid)
            if not node:
                continue
            if not names or names[-1] != node.station_name:
                names.append(node.station_name)
        return names


def map_bakeries_to_stations(
    ranked_bakeries: List[Dict[str, Any]],
    graph: SubwayGraph,
    max_walk_min: float = MAX_WALK_TO_STATION_MIN,
) -> List[BakeryStationMapping]:
    mappings: List[BakeryStationMapping] = []

    for bakery in ranked_bakeries:
        lat, lng = _extract_lat_lon(bakery)
        if lat == 0.0 and lng == 0.0:
            continue

        nearest = graph.nearest_node(lat, lng, max_walk_min=max_walk_min)
        if not nearest:
            continue

        station_node_id, walk_minutes = nearest
        mappings.append(
            BakeryStationMapping(
                bakery=bakery,
                station_node_id=station_node_id,
                walk_minutes=walk_minutes,
            )
        )

    mappings.sort(
        key=lambda m: (
            -_safe_float(m.bakery.get("final_score"), 0.0),
            m.walk_minutes,
        )
    )
    return mappings


def _travel_cost(
    graph: SubwayGraph,
    from_nid: str,
    to_nid: str,
    from_seq: int,
    to_seq: int,
    last_direction: int,
) -> Tuple[float, List[str], int]:
    cost, path = graph.dijkstra(from_nid, to_nid)
    if not path:
        return float("inf"), [], 0

    transfers = graph.count_transfers(path)

    direction = 0
    if len(path) >= 2:
        fn = graph.nodes.get(path[0])
        tn = graph.nodes.get(path[-1])
        if fn and tn and fn.line == tn.line:
            direction = 1 if tn.seq > fn.seq else -1

    if last_direction != 0 and direction != 0 and direction != last_direction:
        cost += BACKTRACK_PENALTY_MIN

    return cost, path, transfers


def plan_transit_route(
    mappings: List[BakeryStationMapping],
    graph: SubwayGraph,
    start_lat: Optional[float] = None,
    start_lng: Optional[float] = None,
    score_key: str = "final_score",
    max_leg_min: float = 15.0,
) -> List[RouteStep]:
    if not mappings:
        return []

    remaining = list(mappings)

    if start_lat is not None and start_lng is not None:
        nearest_start = graph.nearest_node(start_lat, start_lng, max_walk_min=max_leg_min)
        if nearest_start:
            current_nid, _ = nearest_start
        else:
            remaining.sort(key=lambda m: m.bakery.get(score_key, 0.0), reverse=True)
            current_nid = remaining[0].station_node_id
    else:
        remaining.sort(key=lambda m: m.bakery.get(score_key, 0.0), reverse=True)
        current_nid = remaining[0].station_node_id

    current_seq = getattr(graph.nodes.get(current_nid), "seq", 0)
    last_direction = 0
    current_time = 0.0
    steps: List[RouteStep] = []

    while remaining:
        best_cost = float("inf")
        best_idx = None
        best_path: List[str] = []
        best_transfers = 0
        best_direction = 0

        for i, mapping in enumerate(remaining):
            subway_cost, path, transfers = _travel_cost(
                graph=graph,
                from_nid=current_nid,
                to_nid=mapping.station_node_id,
                from_seq=current_seq,
                to_seq=getattr(graph.nodes.get(mapping.station_node_id), "seq", 0),
                last_direction=last_direction,
            )

            if not path:
                continue

            total_cost = subway_cost + mapping.walk_minutes

            if total_cost > max_leg_min:
                continue

            if mapping.walk_minutes > MAX_WALK_TO_STATION_MIN:
                continue

            direction = 0
            if len(path) >= 2:
                fn = graph.nodes.get(path[0])
                tn = graph.nodes.get(path[-1])
                if fn and tn and fn.line == tn.line:
                    direction = 1 if tn.seq > fn.seq else -1

            score_bonus = _safe_float(mapping.bakery.get(score_key), 0.0) * 0.15
            effective_cost = total_cost - score_bonus

            if effective_cost < best_cost:
                best_cost = effective_cost
                best_idx = i
                best_path = path
                best_transfers = transfers
                best_direction = direction

        if best_idx is None:
            break

        chosen = remaining.pop(best_idx)
        real_travel = 0.0
        if steps:
            prev_station = current_nid
            subway_cost, _path, _transfers = _travel_cost(
                graph=graph,
                from_nid=prev_station,
                to_nid=chosen.station_node_id,
                from_seq=current_seq,
                to_seq=getattr(graph.nodes.get(chosen.station_node_id), "seq", 0),
                last_direction=last_direction,
            )[:3]
            real_travel = subway_cost + chosen.walk_minutes
        else:
            real_travel = chosen.walk_minutes

        current_time += real_travel
        steps.append(
            RouteStep(
                bakery=chosen.bakery,
                arrival_time_min=current_time,
                travel_from_prev_min=real_travel,
                walk_to_bakery_min=chosen.walk_minutes,
                subway_path=graph.path_to_station_names(best_path),
                transfer_count=best_transfers,
            )
        )

        current_nid = chosen.station_node_id
        current_seq = getattr(graph.nodes.get(current_nid), "seq", 0)
        if best_direction != 0:
            last_direction = best_direction

        current_time += 15.0

    return steps


def optimize_transit_bakery_route(
    ranked_bakeries: List[Dict[str, Any]],
    subway_json_path: str,
    *,
    start_lat: Optional[float] = None,
    start_lng: Optional[float] = None,
    score_key: str = "final_score",
    max_walk_min: float = MAX_WALK_TO_STATION_MIN,
    max_leg_min: float = 45.0,
    max_results: int = 10,
) -> Tuple[List[Dict[str, Any]], List[RouteStep]]:
    graph = SubwayGraph(subway_json_path)

    if not graph.nodes:
        logger.warning("[RouteOpt] 지하철 그래프 비어있음, 원본 순서 반환")
        return ranked_bakeries[:max_results], []

    mappings = map_bakeries_to_stations(ranked_bakeries, graph, max_walk_min)
    if not mappings:
        logger.warning("[RouteOpt] 역 매핑 실패, 원본 순서 반환")
        return ranked_bakeries[:max_results], []

    mappings = mappings[:max_results]

    steps = plan_transit_route(
        mappings=mappings,
        graph=graph,
        start_lat=start_lat,
        start_lng=start_lng,
        score_key=score_key,
        max_leg_min=max_leg_min,
    )

    ordered_bakeries = [step.bakery for step in steps]

    mapped_set = {id(m.bakery) for m in mappings}
    unmapped = [b for b in ranked_bakeries if id(b) not in mapped_set]
    ordered_bakeries.extend(unmapped[:max(0, max_results - len(ordered_bakeries))])

    if steps:
        logger.info(
            "[RouteOpt] 최적 경로 완료: %s개 빵집, 총 이동 %.0f분",
            len(ordered_bakeries[:max_results]),
            steps[-1].arrival_time_min,
        )
    else:
        logger.info("[RouteOpt] 경로 없음")

    return ordered_bakeries[:max_results], steps