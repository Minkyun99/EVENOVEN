# schemas.py

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from typing import Optional, Literal, List
from enum import Enum


class TransportMode(str, Enum):
    WALK = "walk"
    SUBWAY = "subway"
    BUS = "bus"
    TRANSIT_MIXED = "transit_mixed"
    CAR = "car"  # 이미 자차 로직이 있다면 그대로 사용



@dataclass
class DateTimeConstraint:
    start_date: Optional[date] = None
    end_date: Optional[date] = None

    start_time: Optional[time] = None
    end_time: Optional[time] = None

    weekdays: List[int] = field(default_factory=list)

    # 메시지/키워드 해석 보조 플래그
    is_today_request: bool = False
    is_immediate_request: bool = False
    use_now_if_missing: bool = False

    # request_parser 호환 플래그
    has_date_range: bool = False
    has_time_range: bool = False
    has_explicit_date: bool = False
    has_explicit_time: bool = False

    # 일정 관련 보조값
    trip_days: int = 1

    # 필요 시 확장용
    raw_text: str = ""


@dataclass
class LocationFilter:
    """
    위치 필터 정보.
    kind:
      - "none"     : 위치 제약 없음
      - "city"     : 도시 단위 필터 (예: 대전 전체)
      - "district" : 행정구역(구/동) 필터 (예: 유성구, 도안동)
      - "point"    : 좌표 + 반경 km 필터 (예: 대전역 근처 2km)
    """
    kind: Literal["none", "city", "district", "point"] = "none"

    # 행정구역 기반 필터용
    city: Optional[str] = None          # 예: "대전"
    district: Optional[str] = None      # 예: "유성구", "도안동"
    name: Optional[str] = None

    # 포인트 기반 필터용
    lat: Optional[float] = None
    lon: Optional[float] = None
    radius_km: Optional[float] = None   # None이면 기본값(내부 로직) 사용
