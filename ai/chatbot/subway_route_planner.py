"""
subway_route_planner.py
=======================
지하철 노선 그래프 기반 빵집 투어 경로 최적화 모듈.

핵심 알고리즘
-------------
1. subway_transfer_grouped.json 을 파싱해 역 그래프(인접 리스트)를 구성
   - 같은 노선의 인접 역: 이동 비용 = 평균 역 간 시간(~2.5분)
   - 환승역: 환승 패널티(~5분) 적용 엣지 추가

2. BFS / Dijkstra 로 두 역 사이 최단 경로(환승 최소) 탐색

3. 랭킹된 빵집 각각에 가장 가까운 역을 매핑

4. Greedy Nearest-Neighbor TSP 로 방문 순서 결정
   - 현재 위치에서 다음 빵집까지 "지하철 이동 비용 + 도보 비용"이
     가장 낮은 곳을 우선 선택
   - 이미 지나친 역 방향으로 되돌아가는 경우 패널티 부여
     (역 인덱스 역행 비용)

5. 최종 결과에 이동 경로 메타데이터 포함
"""

from __future__ import annotations

import json
import math
import heapq
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ============================================================
# 상수
# ============================================================

AVG_STATION_TRAVEL_MIN = 2.5    # 인접 역 간 평균 이동 시간(분)
TRANSFER_PENALTY_MIN = 5.0      # 환승 패널티(분)
WALK_SPEED_KMH = 4.0            # 도보 속도(km/h)
MAX_WALK_TO_STATION_MIN = 25.0  # 빵집 → 역 최대 도보 허용(분)
BACKTRACK_PENALTY_MIN = 8.0     # 이미 지나친 방향으로 역행 시 추가 비용(분)


# ============================================================
# 데이터 구조
# ============================================================

@dataclass
class SubwayNode:
    """그래프의 한 노드 = 특정 호선의 한 역"""
    node_id: str            # "{line}:{station_name}"
    station_name: str
    line: str
    lat: float
    lng: float
    seq: int = 0            # 해당 호선 내 순서 인덱스 (역방향 탐지용)
    is_operational: bool = True


@dataclass
class SubwayEdge:
    to_node_id: str
    cost_min: float         # 이동 비용(분)
    is_transfer: bool = False


@dataclass
class BakeryStationMapping:
    """빵집 ↔ 가장 가까운 역 매핑"""
    bakery: Dict[str, Any]
    station_node_id: str
    station_name: str
    walk_minutes: float
    lat: float
    lng: float


@dataclass
class RouteStep:
    """투어 한 구간"""
    bakery: Dict[str, Any]
    arrival_time_min: float
    travel_from_prev_min: float
    walk_to_bakery_min: float
    subway_path: List[str]          # 거쳐간 역 이름 리스트
    transfer_count: int


# ============================================================
# 거리/시간 유틸
# ============================================================

def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _walk_minutes(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dist_km = _haversine_km(lat1, lon1, lat2, lon2)
    return (dist_km / WALK_SPEED_KMH) * 60.0


# ============================================================
# 지하철 그래프 구성
# ============================================================

class SubwayGraph:
    """
    subway_transfer_grouped.json 을 파싱해 방향 없는 역 그래프를 구성.

    노드 ID 형식: "{호선}:{역명}"  예) "2호선:강남"
    환승 엣지  : "{호선A}:{역명}" ↔ "{호선B}:{역명}"  (TRANSFER_PENALTY_MIN 비용)
    """

    def __init__(self, json_path: str):
        self.nodes: Dict[str, SubwayNode] = {}
        self.adj: Dict[str, List[SubwayEdge]] = {}
        self._load(json_path)

    def _node_id(self, line: str, name: str) -> str:
        return f"{line}:{name}"

    def _add_node(self, node: SubwayNode):
        if node.node_id not in self.nodes:
            self.nodes[node.node_id] = node
            self.adj[node.node_id] = []

    def _add_edge(self, a: str, b: str, cost: float, is_transfer: bool = False):
        self.adj[a].append(SubwayEdge(to_node_id=b, cost_min=cost, is_transfer=is_transfer))
        self.adj[b].append(SubwayEdge(to_node_id=a, cost_min=cost, is_transfer=is_transfer))

    def _load(self, json_path: str):
        path = Path(json_path)
        if not path.exists():
            logger.warning(f"[SubwayGraph] JSON 파일 없음: {json_path}")
            return

        with open(path, "r", encoding="utf-8") as f:
            data: Dict[str, List[Dict]] = json.load(f)

        # 1) 노드 생성 + 호선 내 인접 역 엣지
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
                    lat=s.get("lat", 0.0),
                    lng=s.get("lng", 0.0),
                    seq=seq,
                    is_operational=True,
                )
                self._add_node(node)

                if prev_node_id:
                    self._add_edge(prev_node_id, nid, AVG_STATION_TRAVEL_MIN)

                prev_node_id = nid

        # 2) 환승 엣지 구성
        #    available_transfers 필드에 환승 가능 노선명이 나열돼 있으면,
        #    같은 역명의 해당 노선 노드와 환승 엣지로 연결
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
                        # 중복 엣지 방지
                        existing = {e.to_node_id for e in self.adj[src_nid] if e.is_transfer}
                        if dst_nid not in existing:
                            self._add_edge(src_nid, dst_nid, TRANSFER_PENALTY_MIN, is_transfer=True)

        logger.info(
            f"[SubwayGraph] 로드 완료: 노드 {len(self.nodes)}개, "
            f"총 엣지 {sum(len(v) for v in self.adj.values()) // 2}개"
        )

    def dijkstra(
        self,
        src_node_id: str,
        dst_node_id: str,
    ) -> Tuple[float, List[str]]:
        """
        Dijkstra로 두 노드 사이 최단 경로(분) 반환.
        Returns: (total_cost_min, [node_id 경로])
        경로가 없으면 (inf, []) 반환.
        """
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

        # 경로 역추적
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
        """
        주어진 좌표에서 가장 가까운 역 노드 ID와 도보 시간(분) 반환.
        max_walk_min 초과 시 None.
        """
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

    def path_to_station_names(self, path: List[str]) -> List[str]:
        """node_id 경로를 역명 리스트로 변환"""
        names: List[str] = []
        for nid in path:
            node = self.nodes.get(nid)
            if node:
                label = f"{node.station_name}({node.line})" if len(path) > 1 else node.station_name
                names.append(label)
        return names

    def count_transfers(self, path: List[str]) -> int:
        """경로에서 환승 횟수 계산"""
        transfers = 0
        for i in range(1, len(path)):
            a = self.nodes.get(path[i - 1])
            b = self.nodes.get(path[i])
            if a and b and a.station_name == b.station_name and a.line != b.line:
                transfers += 1
        return transfers


# ============================================================
# 빵집 → 역 매핑
# ============================================================

def map_bakeries_to_stations(
    bakeries: List[Dict[str, Any]],
    graph: SubwayGraph,
    max_walk_min: float = MAX_WALK_TO_STATION_MIN,
) -> List[BakeryStationMapping]:
    """
    각 빵집에 가장 가까운 지하철역을 매핑.
    역까지 도보 max_walk_min 초과하면 제외.
    """
    result: List[BakeryStationMapping] = []

    for bakery in bakeries:
        try:
            lat = float(bakery.get("latitude") or bakery.get("lat") or 0)
            lng = float(bakery.get("longitude") or bakery.get("lng") or bakery.get("lon") or 0)
        except Exception:
            continue

        if lat == 0 and lng == 0:
            continue

        nearest = graph.nearest_node(lat, lng, max_walk_min)
        if nearest is None:
            continue

        nid, walk_min = nearest
        node = graph.nodes[nid]

        result.append(BakeryStationMapping(
            bakery=bakery,
            station_node_id=nid,
            station_name=node.station_name,
            walk_minutes=walk_min,
            lat=lat,
            lng=lng,
        ))

    logger.info(
        f"[RouteOpt] 역 매핑 완료: {len(bakeries)}개 빵집 → {len(result)}개 매핑 성공 "
        f"(최대 도보 {max_walk_min}분 이내)"
    )
    return result


# ============================================================
# 그리디 TSP (역행 패널티 포함)
# ============================================================

def _travel_cost(
    graph: SubwayGraph,
    from_nid: str,
    to_nid: str,
    from_seq: int,     # 현재 역의 호선 내 순서 (역행 탐지용)
    to_seq: int,
    last_direction: int,  # +1: 순방향, -1: 역방향, 0: 미정
) -> Tuple[float, List[str], int]:
    """
    from_nid → to_nid 까지의 지하철 이동 비용(분) + 역방향 패널티.
    Returns: (total_cost_min, path_node_ids, transfer_count)
    """
    cost, path = graph.dijkstra(from_nid, to_nid)
    if cost == float("inf"):
        # 경로 없으면 직선거리 추정 (fallback)
        fn = graph.nodes.get(from_nid)
        tn = graph.nodes.get(to_nid)
        if fn and tn:
            dist_km = _haversine_km(fn.lat, fn.lng, tn.lat, tn.lng)
            cost = (dist_km / 30.0) * 60.0  # 평균 30km/h
        path = []

    transfers = graph.count_transfers(path)

    # 역행 패널티: 같은 노선에서 이미 지나친 방향으로 돌아가면 추가 비용
    direction = 0
    if len(path) >= 2:
        fn = graph.nodes.get(path[0])
        tn = graph.nodes.get(path[-1])
        if fn and tn and fn.line == tn.line:
            direction = 1 if tn.seq > fn.seq else -1

    if last_direction != 0 and direction != 0 and direction != last_direction:
        cost += BACKTRACK_PENALTY_MIN
        logger.debug(f"[RouteOpt] 역행 패널티 {BACKTRACK_PENALTY_MIN}분 적용: {from_nid} → {to_nid}")

    return cost, path, transfers


def plan_transit_route(
    mappings: List[BakeryStationMapping],
    graph: SubwayGraph,
    start_lat: Optional[float] = None,
    start_lng: Optional[float] = None,
    score_key: str = "final_score",
) -> List[RouteStep]:
    """
    그리디 Nearest-Neighbor TSP로 방문 순서 결정.

    - 시작점: start_lat/lng가 있으면 해당 좌표 기준 최가까운 역에서 출발
              없으면 점수가 가장 높은 빵집부터 시작
    - 비용 함수: 지하철 이동 시간 + 도보 시간 + 역행 패널티
    - 이미 방문한 빵집은 후보에서 제거
    """
    if not mappings:
        return []

    remaining = list(mappings)
    ordered: List[BakeryStationMapping] = []

    # 시작 역 결정
    if start_lat is not None and start_lng is not None:
        nearest_start = graph.nearest_node(start_lat, start_lng)
        if nearest_start:
            current_nid, _ = nearest_start
        else:
            # 가장 점수 높은 빵집 역에서 시작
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
        best_idx = 0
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
            total_cost = subway_cost + mapping.walk_minutes

            if total_cost < best_cost:
                best_cost = total_cost
                best_idx = i
                best_path = path
                best_transfers = transfers
                # 방향 업데이트
                if len(path) >= 2:
                    fn = graph.nodes.get(path[0])
                    tn = graph.nodes.get(path[-1])
                    if fn and tn and fn.line == tn.line:
                        best_direction = 1 if tn.seq > fn.seq else -1

        chosen = remaining.pop(best_idx)
        current_time += best_cost
        ordered.append(chosen)

        steps.append(RouteStep(
            bakery=chosen.bakery,
            arrival_time_min=current_time,
            travel_from_prev_min=best_cost,
            walk_to_bakery_min=chosen.walk_minutes,
            subway_path=graph.path_to_station_names(best_path),
            transfer_count=best_transfers,
        ))

        current_nid = chosen.station_node_id
        current_seq = getattr(graph.nodes.get(current_nid), "seq", 0)
        if best_direction != 0:
            last_direction = best_direction

        # 방문 후 체류 시간 (기본 15분)
        stay_min = 15.0
        current_time += stay_min

    return steps


# ============================================================
# Public API
# ============================================================

def optimize_transit_bakery_route(
    ranked_bakeries: List[Dict[str, Any]],
    subway_json_path: str,
    *,
    start_lat: Optional[float] = None,
    start_lng: Optional[float] = None,
    score_key: str = "final_score",
    max_walk_min: float = MAX_WALK_TO_STATION_MIN,
    max_results: int = 10,
) -> Tuple[List[Dict[str, Any]], List[RouteStep]]:
    """
    대중교통(지하철+버스) 모드에서 빵집 투어 최적 경로를 계산.

    Parameters
    ----------
    ranked_bakeries : 이미 랭킹된 빵집 리스트
    subway_json_path: subway_transfer_grouped.json 경로
    start_lat/lng   : 출발 좌표 (없으면 점수 1위 빵집에서 시작)
    score_key       : 빵집 dict 내 점수 키
    max_walk_min    : 빵집→역 최대 도보 허용(분)
    max_results     : 최대 추천 수

    Returns
    -------
    (정렬된 빵집 리스트, RouteStep 리스트)
    """
    graph = SubwayGraph(subway_json_path)

    if not graph.nodes:
        logger.warning("[RouteOpt] 지하철 그래프 비어있음, 원본 순서 반환")
        return ranked_bakeries[:max_results], []

    # 역 매핑
    mappings = map_bakeries_to_stations(ranked_bakeries, graph, max_walk_min)

    if not mappings:
        logger.warning("[RouteOpt] 역 매핑 실패, 원본 순서 반환")
        return ranked_bakeries[:max_results], []

    # 상위 max_results 개로 제한
    mappings = mappings[:max_results]

    # 그리디 TSP
    steps = plan_transit_route(
        mappings=mappings,
        graph=graph,
        start_lat=start_lat,
        start_lng=start_lng,
        score_key=score_key,
    )

    ordered_bakeries = [step.bakery for step in steps]

    # 매핑되지 않은 빵집(역이 너무 멀었던 것)은 뒤에 붙임
    mapped_set = {id(m.bakery) for m in mappings}
    unmapped = [b for b in ranked_bakeries if id(b) not in mapped_set]
    ordered_bakeries.extend(unmapped[:max(0, max_results - len(ordered_bakeries))])

    logger.info(
        f"[RouteOpt] 최적 경로 완료: {len(ordered_bakeries)}개 빵집, "
        f"총 이동 {steps[-1].arrival_time_min:.0f}분" if steps else "[RouteOpt] 경로 없음"
    )

    return ordered_bakeries[:max_results], steps


def format_route_steps(steps: List[RouteStep], start_time_min: int = 600) -> List[Dict[str, Any]]:
    """
    RouteStep 리스트를 프론트 응답에 포함할 dict 리스트로 변환.
    start_time_min: 출발 시각 (분, 기본 600 = 10:00)
    """
    result = []
    cumulative = start_time_min

    for i, step in enumerate(steps):
        travel = step.travel_from_prev_min
        cumulative += travel if i > 0 else 0

        arrival_total = int(cumulative)
        arrival_h = (arrival_total // 60) % 24
        arrival_m = arrival_total % 60

        stay = 15
        depart_total = arrival_total + stay
        depart_h = (depart_total // 60) % 24
        depart_m = depart_total % 60

        cumulative = depart_total

        result.append({
            "order": i + 1,
            "bakery_name": step.bakery.get("name") or step.bakery.get("slug_en") or f"빵집 {i+1}",
            "arrival_time": f"{arrival_h:02d}:{arrival_m:02d}",
            "departure_time": f"{depart_h:02d}:{depart_m:02d}",
            "travel_min": round(travel, 1),
            "walk_to_bakery_min": round(step.walk_to_bakery_min, 1),
            "subway_path": step.subway_path,
            "transfer_count": step.transfer_count,
        })

    return result
