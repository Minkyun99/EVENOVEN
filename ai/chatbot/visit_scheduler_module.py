from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from schemas import DateTimeConstraint
from time_module import (
    can_visit_at,
    compute_day_visit_capacity,
    get_trip_days,
)


@dataclass(frozen=True)
class VisitSchedulePolicy:
    single_day_max: int = 8
    multi_day_per_day: int = 5
    default_start_minutes: int = 10 * 60
    open_run_arrive_early_cap_min: int = 25
    soldout_risk_after_open_min: int = 180


DEFAULT_VISIT_SCHEDULE_POLICY = VisitSchedulePolicy()


def _minutes_from_time(dt_obj) -> int:
    return dt_obj.hour * 60 + dt_obj.minute


def infer_trip_dates(
    dt_constraint: DateTimeConstraint,
    now_dt: Optional[datetime] = None,
) -> List[date]:
    now_dt = now_dt or datetime.now()
    start_date = getattr(dt_constraint, "start_date", None)
    end_date = getattr(dt_constraint, "end_date", None)

    if not start_date and not end_date:
        return [now_dt.date()]
    if start_date and not end_date:
        end_date = start_date
    if end_date and not start_date:
        start_date = end_date

    if not start_date or not end_date:
        return [now_dt.date()]

    days: List[date] = []
    current = start_date
    while current <= end_date and len(days) < 3:
        days.append(current)
        current = current.fromordinal(current.toordinal() + 1)
    return days or [now_dt.date()]


def infer_day_start_minutes(
    dt_constraint: DateTimeConstraint,
    trip_date: date,
    now_dt: Optional[datetime] = None,
    policy: VisitSchedulePolicy = DEFAULT_VISIT_SCHEDULE_POLICY,
) -> int:
    now_dt = now_dt or datetime.now()

    start_time = getattr(dt_constraint, "start_time", None)
    if start_time is not None:
        return _minutes_from_time(start_time)

    is_today_request = bool(getattr(dt_constraint, "is_today_request", False))
    is_immediate_request = bool(getattr(dt_constraint, "is_immediate_request", False))

    if trip_date == now_dt.date() and (is_today_request or is_immediate_request or getattr(dt_constraint, "use_now_if_missing", False)):
        return _minutes_from_time(now_dt.time())

    if trip_date == now_dt.date() and getattr(dt_constraint, "start_date", None) == now_dt.date():
        return _minutes_from_time(now_dt.time())

    return policy.default_start_minutes


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None"):
            return default
        return float(value)
    except Exception:
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, "", "None"):
            return default
        return int(value)
    except Exception:
        return default


def estimate_wait_minutes(
    bakery: Dict[str, Any],
    popularity_score: float,
    start_minutes: int,
) -> int:
    base = 5

    if popularity_score >= 8.5:
        base = 18
    elif popularity_score >= 7.0:
        base = 12
    elif popularity_score >= 5.5:
        base = 8

    hour = start_minutes // 60
    if 10 <= hour <= 13 or 17 <= hour <= 19:
        base += 5

    return int(base)


def open_run_priority_score(
    bakery: Dict[str, Any],
    day_info: Optional[Dict[str, Any]],
    popularity_score: float,
    expected_wait_min: int,
    day_start_minutes: int,
    policy: VisitSchedulePolicy = DEFAULT_VISIT_SCHEDULE_POLICY,
) -> float:
    if not day_info or day_info.get("is_closed"):
        return -9999.0

    open_t = day_info.get("open")
    if not open_t:
        return -9999.0

    open_min = open_t.hour * 60 + open_t.minute
    delta = abs(open_min - day_start_minutes)

    score = 0.0
    score += popularity_score * 2.0
    score += expected_wait_min * 0.8

    if delta <= 180:
        score += max(0.0, 180 - delta) / 10.0

    route_order = _safe_int(bakery.get("_route_order"), 999)
    score += max(0, 20 - route_order) * 0.2

    return score


def reorder_for_open_run(
    bakeries: List[Dict[str, Any]],
    business_hours_index: Dict[str, Dict[int, Dict[str, Any]]],
    review_stats_cache: Dict[str, Any],
    trip_date: date,
    day_start_minutes: int,
    *,
    popularity_func,
    policy: VisitSchedulePolicy = DEFAULT_VISIT_SCHEDULE_POLICY,
) -> List[Dict[str, Any]]:
    scored: List[Dict[str, Any]] = []

    for bakery in bakeries:
        name = bakery.get("name") or bakery.get("slug_en") or ""
        weekly = business_hours_index.get(name, {})
        day_info = weekly.get(trip_date.weekday())
        popularity = float(popularity_func(bakery, review_stats_cache))
        wait_min = estimate_wait_minutes(bakery, popularity, day_start_minutes)
        score = open_run_priority_score(
            bakery=bakery,
            day_info=day_info,
            popularity_score=popularity,
            expected_wait_min=wait_min,
            day_start_minutes=day_start_minutes,
            policy=policy,
        )
        item = dict(bakery)
        item["_popularity_score_runtime"] = popularity
        item["_expected_wait_runtime"] = wait_min
        item["_open_run_priority"] = score
        scored.append(item)

    # 상위 몇 개만 오픈런 가치 반영, 나머지는 route order 유지
    top = sorted(
        scored,
        key=lambda b: (
            -_safe_float(b.get("_open_run_priority"), -9999.0),
            _safe_int(b.get("_route_order"), 999),
        ),
    )

    promoted: List[Dict[str, Any]] = []
    others: List[Dict[str, Any]] = []

    for item in top:
        if _safe_float(item.get("_open_run_priority"), -9999.0) >= 18.0 and len(promoted) < 2:
            promoted.append(item)
        else:
            others.append(item)

    others = sorted(others, key=lambda b: _safe_int(b.get("_route_order"), 999))
    return promoted + others


def schedule_bakery_visits(
    ranked_bakeries: List[Dict[str, Any]],
    business_hours_index: Dict[str, Dict[int, Dict[str, Any]]],
    review_stats_cache: Dict[str, Any],
    dt_constraint: DateTimeConstraint,
    *,
    avg_purchase_minutes: int,
    popularity_func,
    now_dt: Optional[datetime] = None,
    policy: VisitSchedulePolicy = DEFAULT_VISIT_SCHEDULE_POLICY,
) -> List[Dict[str, Any]]:
    now_dt = now_dt or datetime.now()

    if not ranked_bakeries:
        return []

    trip_dates = infer_trip_dates(dt_constraint, now_dt=now_dt)
    trip_days = min(get_trip_days(dt_constraint), len(trip_dates))
    trip_dates = trip_dates[:trip_days]

    if trip_days <= 1:
        total_limit = policy.single_day_max
        per_day_limit = policy.single_day_max
    else:
        total_limit = trip_days * policy.multi_day_per_day
        per_day_limit = policy.multi_day_per_day

    pool = list(ranked_bakeries[:total_limit])
    scheduled: List[Dict[str, Any]] = []

    for day_idx, trip_date in enumerate(trip_dates, start=1):
        if not pool:
            break

        day_start_minutes = infer_day_start_minutes(
            dt_constraint=dt_constraint,
            trip_date=trip_date,
            now_dt=now_dt,
            policy=policy,
        )

        day_candidates = reorder_for_open_run(
            bakeries=pool,
            business_hours_index=business_hours_index,
            review_stats_cache=review_stats_cache,
            trip_date=trip_date,
            day_start_minutes=day_start_minutes,
            popularity_func=popularity_func,
            policy=policy,
        )

        current_time_min = day_start_minutes
        day_scheduled: List[Dict[str, Any]] = []
        used_ids = set()

        for bakery in day_candidates:
            if len(day_scheduled) >= per_day_limit:
                break

            bakery_key = id(bakery)
            if bakery_key in used_ids:
                continue

            name = bakery.get("name") or bakery.get("slug_en") or ""
            if not name:
                continue

            travel_min = _safe_int(round(_safe_float(bakery.get("_route_travel_min"), 0.0)))
            route_order = _safe_int(bakery.get("_route_order"), 999)
            popularity = float(bakery.get("_popularity_score_runtime", popularity_func(bakery, review_stats_cache)))
            expected_wait = _safe_int(bakery.get("_expected_wait_runtime"), estimate_wait_minutes(bakery, popularity, current_time_min))

            weekly = business_hours_index.get(name, {})
            day_info = weekly.get(trip_date.weekday())
            if not day_info or day_info.get("is_closed"):
                continue

            open_t = day_info.get("open")
            open_min = open_t.hour * 60 + open_t.minute if open_t else None

            arrival_candidate = current_time_min + travel_min

            # 인기점수 높고 웨이팅 긴 가게는 오픈 전 도착 허용
            if open_min is not None and popularity >= 7.5 and expected_wait >= 10:
                early_cap = min(policy.open_run_arrive_early_cap_min, expected_wait)
                arrival_candidate = min(arrival_candidate, max(0, open_min - early_cap))

            feasible, adjusted_arrival, depart_minutes, used_day_info = can_visit_at(
                bakery_name=name,
                business_hours_index=business_hours_index,
                visit_date=trip_date,
                arrival_minutes=arrival_candidate,
                stay_minutes=avg_purchase_minutes + expected_wait,
            )
            if not feasible or adjusted_arrival is None or depart_minutes is None:
                continue

            # 품절 리스크: 인기 높은 가게는 오픈 후 3시간 이상 지났으면 늦은 방문 감점
            if open_min is not None and popularity >= 8.0:
                if adjusted_arrival - open_min > policy.soldout_risk_after_open_min:
                    continue

            item = dict(bakery)
            item["_trip_day_index"] = day_idx
            item["_visit_date"] = trip_date.isoformat()
            item["_arrival_time_min"] = adjusted_arrival
            item["_expected_wait_min"] = expected_wait
            item["_stay_min"] = avg_purchase_minutes
            item["_depart_time_min"] = depart_minutes
            item["_wait_open_min"] = max(0, (open_min or adjusted_arrival) - arrival_candidate) if open_min is not None else 0
            item["_business_day_info"] = used_day_info
            item["_runtime_popularity_score"] = popularity
            item["_route_order"] = route_order

            day_scheduled.append(item)
            used_ids.add(bakery_key)
            current_time_min = depart_minutes

        scheduled.extend(day_scheduled)

        scheduled_ids = {id(x) for x in day_candidates if id(x) in used_ids}
        pool = [b for b in pool if id(b) not in scheduled_ids]

    return scheduled