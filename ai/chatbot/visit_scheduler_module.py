from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, time as dtime
from typing import Any, Dict, List, Optional, Tuple

from schemas import DateTimeConstraint
from time_module import (
    can_visit_at,
    compute_day_visit_capacity,
    get_trip_days,
    parse_business_hours_field,
)

logger = logging.getLogger("evenoven.ai.visit_scheduler_module")


@dataclass(frozen=True)
class VisitSchedulePolicy:
    single_day_max: int = 8
    multi_day_per_day: int = 5
    default_start_minutes: int = 10 * 60
    open_run_arrive_early_cap_min: int = 25
    soldout_risk_after_open_min: int = 240
    fallback_close_minutes: int = 20 * 60
    min_gap_between_stops_min: int = 5
    require_open_on_visit_date: bool = True


DEFAULT_VISIT_SCHEDULE_POLICY = VisitSchedulePolicy()

WEEKDAYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def _minutes_from_time(dt_obj) -> int:
    return dt_obj.hour * 60 + dt_obj.minute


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


def _safe_str(value: Any) -> str:
    return str(value or "").strip()


def _normalize_name(value: Any) -> str:
    text = _safe_str(value).lower()
    text = re.sub(r"\s+", "", text)
    return text


def _minutes(t: dtime) -> int:
    return t.hour * 60 + t.minute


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

    if trip_date == now_dt.date() and (
        is_today_request
        or is_immediate_request
        or getattr(dt_constraint, "use_now_if_missing", False)
    ):
        return _minutes_from_time(now_dt.time())

    if trip_date == now_dt.date() and getattr(dt_constraint, "start_date", None) == now_dt.date():
        return _minutes_from_time(now_dt.time())

    return policy.default_start_minutes


def estimate_wait_minutes(
    bakery: Dict[str, Any],
    popularity_score: float,
    start_minutes: int,
) -> int:
    explicit = bakery.get("_waiting_time_minutes")
    if explicit not in (None, "", "None"):
        val = _safe_int(explicit, -1)
        if val >= 0:
            return val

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

    if bakery.get("_is_openrun_candidate"):
        base += 5

    return int(base)


def _build_normalized_index(
    business_hours_index: Dict[str, Dict[int, Dict[str, Any]]]
) -> Dict[str, Dict[int, Dict[str, Any]]]:
    norm_index: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for key, value in business_hours_index.items():
        norm_key = _normalize_name(key)
        if norm_key and norm_key not in norm_index:
            norm_index[norm_key] = value
    return norm_index


def _candidate_name_keys(bakery: Dict[str, Any]) -> List[str]:
    raw_candidates = [
        bakery.get("name"),
        bakery.get("bakery_name"),
        bakery.get("slug_en"),
        bakery.get("slug"),
        bakery.get("title"),
    ]
    result: List[str] = []
    seen = set()
    for raw in raw_candidates:
        text = _safe_str(raw)
        if not text:
            continue
        if text not in seen:
            seen.add(text)
            result.append(text)
    return result


def _resolve_weekly_schedule(
    bakery: Dict[str, Any],
    business_hours_index: Dict[str, Dict[int, Dict[str, Any]]],
    normalized_index: Dict[str, Dict[int, Dict[str, Any]]],
) -> Tuple[Optional[Dict[int, Dict[str, Any]]], Optional[str]]:
    for key in _candidate_name_keys(bakery):
        weekly = business_hours_index.get(key)
        if weekly:
            return weekly, key

    for key in _candidate_name_keys(bakery):
        norm_key = _normalize_name(key)
        if not norm_key:
            continue
        weekly = normalized_index.get(norm_key)
        if weekly:
            return weekly, key

    weekly_info: Dict[int, Dict[str, Any]] = {}
    has_any = False
    for idx, wd in enumerate(WEEKDAYS):
        raw = _safe_str(bakery.get(wd))
        if not raw:
            continue
        parsed = parse_business_hours_field(raw)
        if parsed is None:
            continue
        if isinstance(parsed, tuple):
            open_t, close_t, last_order_t = parsed
            weekly_info[idx] = {
                "open": open_t,
                "close": close_t,
                "last_order": last_order_t,
                "is_closed": False,
            }
        else:
            weekly_info[idx] = parsed
        has_any = True

    if has_any:
        keys = _candidate_name_keys(bakery)
        return weekly_info, keys[0] if keys else None

    return None, None


def _get_day_info(
    bakery: Dict[str, Any],
    business_hours_index: Dict[str, Dict[int, Dict[str, Any]]],
    normalized_index: Dict[str, Dict[int, Dict[str, Any]]],
    trip_date: date,
) -> Tuple[Optional[Dict[str, Any]], Optional[str], Optional[Dict[int, Dict[str, Any]]]]:
    weekly, matched_name = _resolve_weekly_schedule(
        bakery=bakery,
        business_hours_index=business_hours_index,
        normalized_index=normalized_index,
    )
    if not weekly:
        return None, matched_name, None
    return weekly.get(trip_date.weekday()), matched_name, weekly


def _can_visit_with_day_info(
    day_info: Dict[str, Any],
    arrival_minutes: int,
    stay_minutes: int,
) -> Tuple[bool, Optional[int], Optional[int]]:
    if not day_info or day_info.get("is_closed"):
        return False, None, None

    open_t = day_info.get("open")
    close_t = day_info.get("close")
    break_start = day_info.get("break_start")
    break_end = day_info.get("break_end")
    last_order_t = day_info.get("last_order") or close_t

    if not open_t or not close_t:
        return False, None, None

    open_min = _minutes(open_t)
    close_min = _minutes(close_t)
    last_order_min = _minutes(last_order_t)

    arrival = max(arrival_minutes, open_min)
    if break_start and break_end:
        b1 = _minutes(break_start)
        b2 = _minutes(break_end)
        if b1 <= arrival < b2:
            arrival = b2

    depart = arrival + stay_minutes
    if arrival > last_order_min or depart > close_min:
        return False, None, None
    return True, arrival, depart


def _fallback_schedule_without_hours(
    bakery: Dict[str, Any],
    *,
    day_idx: int,
    trip_date: date,
    current_time_min: int,
    travel_min: int,
    avg_purchase_minutes: int,
    expected_wait: int,
    popularity: float,
    route_order: int,
) -> Dict[str, Any]:
    arrival = current_time_min + max(0, travel_min)
    stay = avg_purchase_minutes
    depart = arrival + stay + min(expected_wait, 10)

    item = dict(bakery)
    item["_trip_day_index"] = day_idx
    item["_visit_date"] = trip_date.isoformat()
    item["_arrival_time_min"] = arrival
    item["_expected_wait_min"] = expected_wait
    item["_stay_min"] = stay
    item["_depart_time_min"] = depart
    item["_wait_open_min"] = 0
    item["_business_day_info"] = None
    item["_runtime_popularity_score"] = popularity
    item["_route_order"] = route_order
    item["_schedule_fallback"] = True
    item["_schedule_fallback_reason"] = "missing_business_hours"
    return item


def open_run_priority_score(
    bakery: Dict[str, Any],
    day_info: Optional[Dict[str, Any]],
    popularity_score: float,
    expected_wait_min: int,
    day_start_minutes: int,
    policy: VisitSchedulePolicy = DEFAULT_VISIT_SCHEDULE_POLICY,
) -> float:
    score = 0.0
    score += popularity_score * 2.0
    score += expected_wait_min * 0.8

    route_order = _safe_int(bakery.get("_route_order"), 999)
    score += max(0, 20 - route_order) * 0.2

    if not day_info or day_info.get("is_closed"):
        return score - 2.0

    open_t = day_info.get("open")
    if not open_t:
        return score - 1.0

    open_min = open_t.hour * 60 + open_t.minute
    delta = abs(open_min - day_start_minutes)
    if delta <= 180:
        score += max(0.0, 180 - delta) / 10.0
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
    normalized_index = _build_normalized_index(business_hours_index)
    scored: List[Dict[str, Any]] = []

    for bakery in bakeries:
        day_info, _, _ = _get_day_info(
            bakery=bakery,
            business_hours_index=business_hours_index,
            normalized_index=normalized_index,
            trip_date=trip_date,
        )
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
        total_limit = min(policy.single_day_max, compute_day_visit_capacity(1))
        per_day_limit = total_limit
    else:
        total_limit = trip_days * min(policy.multi_day_per_day, compute_day_visit_capacity(trip_days))
        per_day_limit = min(policy.multi_day_per_day, compute_day_visit_capacity(trip_days))

    # ── 중복 빵집 제거: 같은 bakery_id가 pool에 중복 진입하면
    # 각 일자에 동일 빵집이 반복 배정되는 버그 발생
    seen_ids: set = set()
    deduped: List[Dict[str, Any]] = []
    for b in ranked_bakeries:
        uid = (
            b.get("bakery_id")
            or b.get("id")
            or b.get("_doc_id")
            or b.get("name")
            or str(id(b))
        )
        uid_str = str(uid).strip()
        if uid_str and uid_str not in seen_ids:
            seen_ids.add(uid_str)
            deduped.append(b)

    pool = list(deduped[:total_limit])
    scheduled: List[Dict[str, Any]] = []
    normalized_index = _build_normalized_index(business_hours_index)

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

            name = _safe_str(bakery.get("name") or bakery.get("slug_en"))
            if not name:
                continue

            travel_min = _safe_int(round(_safe_float(bakery.get("_route_travel_min"), 0.0)))
            route_order = _safe_int(bakery.get("_route_order"), 999)
            popularity = float(
                bakery.get("_popularity_score_runtime", popularity_func(bakery, review_stats_cache))
            )
            expected_wait = _safe_int(
                bakery.get("_expected_wait_runtime"),
                estimate_wait_minutes(bakery, popularity, current_time_min),
            )

            day_info, matched_name, resolved_weekly = _get_day_info(
                bakery=bakery,
                business_hours_index=business_hours_index,
                normalized_index=normalized_index,
                trip_date=trip_date,
            )

            if policy.require_open_on_visit_date and (not day_info or day_info.get("is_closed")):
                continue

            arrival_candidate = current_time_min + max(0, travel_min)
            open_min = None
            if day_info and day_info.get("open"):
                open_min = _minutes(day_info["open"])

            if open_min is not None and popularity >= 7.5 and expected_wait >= 10:
                early_cap = min(policy.open_run_arrive_early_cap_min, expected_wait)
                arrival_candidate = min(arrival_candidate, max(0, open_min - early_cap))

            feasible = False
            adjusted_arrival = None
            depart_minutes = None
            used_day_info = day_info

            if matched_name and resolved_weekly:
                try:
                    feasible, adjusted_arrival, depart_minutes, used_day_info = can_visit_at(
                        bakery_name=matched_name,
                        business_hours_index={matched_name: resolved_weekly},
                        visit_date=trip_date,
                        arrival_minutes=arrival_candidate,
                        stay_minutes=avg_purchase_minutes + min(expected_wait, 15),
                    )
                except Exception:
                    feasible = False
                    adjusted_arrival = None
                    depart_minutes = None
                    used_day_info = day_info

            if (not feasible or adjusted_arrival is None or depart_minutes is None) and day_info and not day_info.get("is_closed"):
                relaxed_stay = max(avg_purchase_minutes, avg_purchase_minutes + min(expected_wait, 10))
                feasible2, arrival2, depart2 = _can_visit_with_day_info(
                    day_info=day_info,
                    arrival_minutes=arrival_candidate,
                    stay_minutes=relaxed_stay,
                )
                if feasible2:
                    feasible = True
                    adjusted_arrival = arrival2
                    depart_minutes = depart2
                    used_day_info = day_info

            if not feasible or adjusted_arrival is None or depart_minutes is None:
                if policy.require_open_on_visit_date:
                    continue
                fallback_item = _fallback_schedule_without_hours(
                    bakery=bakery,
                    day_idx=day_idx,
                    trip_date=trip_date,
                    current_time_min=current_time_min,
                    travel_min=travel_min,
                    avg_purchase_minutes=avg_purchase_minutes,
                    expected_wait=expected_wait,
                    popularity=popularity,
                    route_order=route_order,
                )
                day_scheduled.append(fallback_item)
                used_ids.add(bakery_key)
                current_time_min = fallback_item["_depart_time_min"] + policy.min_gap_between_stops_min
                continue

            soldout_risk = False
            if open_min is not None and popularity >= 8.0:
                if adjusted_arrival - open_min > policy.soldout_risk_after_open_min:
                    soldout_risk = True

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
            item["_schedule_fallback"] = False
            item["_matched_business_name"] = matched_name
            item["_soldout_risk"] = soldout_risk

            day_scheduled.append(item)
            used_ids.add(bakery_key)
            current_time_min = depart_minutes + policy.min_gap_between_stops_min

        scheduled.extend(day_scheduled)
        scheduled_ids = {id(x) for x in day_candidates if id(x) in used_ids}
        pool = [b for b in pool if id(b) not in scheduled_ids]

    return scheduled