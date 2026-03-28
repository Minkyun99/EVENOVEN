from __future__ import annotations

import re
from datetime import date, datetime, time as dtime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from schemas import DateTimeConstraint



KST = ZoneInfo("Asia/Seoul")

WEEKDAYS = [
    "monday", "tuesday", "wednesday",
    "thursday", "friday", "saturday", "sunday"
]

KOREAN_WEEKDAY_MAP = {
    0: "월요일",
    1: "화요일",
    2: "수요일",
    3: "목요일",
    4: "금요일",
    5: "토요일",
    6: "일요일",
}

KOREAN_WEEKDAY_TEXT_TO_INDEX = {
    "월": 0, "월요일": 0,
    "화": 1, "화요일": 1,
    "수": 2, "수요일": 2,
    "목": 3, "목요일": 3,
    "금": 4, "금요일": 4,
    "토": 5, "토요일": 5,
    "일": 6, "일요일": 6,
}


class DateTimeParser:
    def extract_datetime_constraint(self, query: str):
        return parse_date_time_from_query(query)

    def is_open_at(self, business_hours, dt):
        return is_open_at(business_hours, dt)

    def is_available_in_period(self, business_hours, start_dt, end_dt):
        return is_available_in_period(business_hours, start_dt, end_dt)


def _now_kst() -> datetime:
    return datetime.now(KST)


def _safe_str(v: Any) -> str:
    return str(v or "").strip()


def _parse_hhmm(token: str) -> Optional[dtime]:
    token = _safe_str(token)
    if not token:
        return None

    m = re.match(r"^(\d{1,2}):(\d{2})$", token)
    if m:
        hh, mm = map(int, m.groups())
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return dtime(hour=hh, minute=mm)

    m = re.match(r"^(\d{1,2})시(?:(\d{1,2})분)?$", token)
    if m:
        hh = int(m.group(1))
        mm = int(m.group(2) or 0)
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return dtime(hour=hh, minute=mm)

    return None


def _minutes(t: dtime) -> int:
    return t.hour * 60 + t.minute


def _time_from_minutes(m: int) -> dtime:
    m = max(0, min(m, 23 * 60 + 59))
    return dtime(hour=m // 60, minute=m % 60)


def _extract_time_range(text: str) -> Optional[Tuple[dtime, dtime]]:
    text = _safe_str(text)

    patterns = [
        r"(\d{1,2}:\d{2})\s*[-~]\s*(\d{1,2}:\d{2})",
        r"(\d{1,2}시(?:\d{1,2}분)?)\s*[-~]\s*(\d{1,2}시(?:\d{1,2}분)?)",
    ]

    for pat in patterns:
        m = re.search(pat, text)
        if not m:
            continue
        t1 = _parse_hhmm(m.group(1))
        t2 = _parse_hhmm(m.group(2))
        if t1 and t2:
            return t1, t2
    return None


def parse_business_hours_field(field: str) -> Optional[Dict[str, Any]]:
    raw = _safe_str(field)
    if not raw:
        return None

    compact = raw.replace(" ", "")

    if any(token in compact for token in ["휴무", "정기휴무", "휴점", "closed", "CLOSED"]):
        return {
            "is_closed": True,
            "open": None,
            "close": None,
            "last_order": None,
            "break_start": None,
            "break_end": None,
            "raw": raw,
        }

    open_close = _extract_time_range(raw)
    if not open_close:
        return None

    open_t, close_t = open_close
    last_order_t: Optional[dtime] = None
    break_start: Optional[dtime] = None
    break_end: Optional[dtime] = None

    last_order_match = re.search(
        r"(?:라스트오더|lastorder|last\s*order)[^\d]*(\d{1,2}:\d{2}|\d{1,2}시(?:\d{1,2}분)?)",
        raw,
        re.IGNORECASE,
    )
    if last_order_match:
        last_order_t = _parse_hhmm(last_order_match.group(1))

    break_match = re.search(
        r"(?:브레이크타임|브레이크|휴게시간|휴게타임|breaktime|break)[^\d]*(\d{1,2}:\d{2}|\d{1,2}시(?:\d{1,2}분)?)\s*[-~]\s*(\d{1,2}:\d{2}|\d{1,2}시(?:\d{1,2}분)?)",
        raw,
        re.IGNORECASE,
    )
    if break_match:
        break_start = _parse_hhmm(break_match.group(1))
        break_end = _parse_hhmm(break_match.group(2))

    return {
        "is_closed": False,
        "open": open_t,
        "close": close_t,
        "last_order": last_order_t,
        "break_start": break_start,
        "break_end": break_end,
        "raw": raw,
    }


def build_business_hours_index(
    bakeries: List[Dict[str, Any]]
) -> Dict[str, Dict[int, Dict[str, Any]]]:
    index: Dict[str, Dict[int, Dict[str, Any]]] = {}

    for b in bakeries:
        name = b.get("name") or b.get("slug_en") or ""
        if not name:
            continue

        weekly_info: Dict[int, Dict[str, Any]] = {}
        has_any = False

        for idx, wd in enumerate(WEEKDAYS):
            field = _safe_str(b.get(wd))
            if not field:
                continue

            parsed = parse_business_hours_field(field)
            if parsed is None:
                continue

            weekly_info[idx] = parsed
            has_any = True

        if has_any:
            index[name] = weekly_info

    return index


def _parse_absolute_dates(text: str) -> List[date]:
    matches = list(re.finditer(r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})", text))
    results: List[date] = []
    for m in matches:
        try:
            y, mm, dd = map(int, m.groups())
            results.append(date(y, mm, dd))
        except Exception:
            continue
    return results


def _parse_time_mentions(text: str) -> List[Tuple[dtime, int]]:
    times: List[Tuple[dtime, int]] = []

    for m in re.finditer(r"(\d{1,2}):(\d{2})", text):
        h, mm = map(int, m.groups())
        if 0 <= h <= 23 and 0 <= mm <= 59:
            times.append((dtime(hour=h, minute=mm), m.start()))

    for m in re.finditer(r"(오전|오후|아침|점심|저녁|밤|새벽)?\s*(\d{1,2})시(?:(\d{1,2})분)?", text):
        prefix = _safe_str(m.group(1))
        h = int(m.group(2))
        mm = int(m.group(3) or 0)

        if prefix in ("오후", "저녁", "밤") and 1 <= h <= 11:
            h += 12
        elif prefix == "새벽" and h == 12:
            h = 0
        elif prefix in ("오전", "아침") and h == 12:
            h = 0

        if 0 <= h <= 23 and 0 <= mm <= 59:
            times.append((dtime(hour=h, minute=mm), m.start()))

    dedup: Dict[Tuple[int, int], Tuple[dtime, int]] = {}
    for t, pos in times:
        dedup[(t.hour, t.minute)] = (t, pos)

    return sorted(dedup.values(), key=lambda x: x[1])


def _next_weekday(base_date: date, target_weekday: int) -> date:
    days_ahead = (target_weekday - base_date.weekday()) % 7
    return base_date + timedelta(days=days_ahead)


def _parse_weekday_date(text: str, today: date) -> Optional[date]:
    compact = _safe_str(text).replace(" ", "")

    if "주말" in compact:
        saturday = _next_weekday(today, 5)
        return saturday

    for token, weekday_idx in KOREAN_WEEKDAY_TEXT_TO_INDEX.items():
        if token in compact:
            return _next_weekday(today, weekday_idx)

    return None


def _compute_trip_days(start_date: Optional[date], end_date: Optional[date]) -> int:
    if not start_date and not end_date:
        return 1
    if start_date and not end_date:
        return 1
    if end_date and not start_date:
        return 1
    if not start_date or not end_date:
        return 1
    return max(1, min(3, (end_date - start_date).days + 1))


def get_trip_days(constraint: DateTimeConstraint) -> int:
    trip_days = getattr(constraint, "trip_days", None)
    if isinstance(trip_days, int) and trip_days > 0:
        return min(trip_days, 3)
    return min(
        _compute_trip_days(
            getattr(constraint, "start_date", None),
            getattr(constraint, "end_date", None),
        ),
        3,
    )


def parse_date_time_from_query(query: str) -> DateTimeConstraint:
    raw = _safe_str(query)
    compact = raw.replace(" ", "")
    now_dt = _now_kst()
    today = now_dt.date()

    abs_dates = _parse_absolute_dates(raw)

    is_today_keyword = any(token in compact for token in ["오늘", "금일"])
    is_immediate_keyword = any(token in compact for token in ["지금", "당장", "바로", "즉시"])
    is_tomorrow_keyword = "내일" in compact
    is_day_after_tomorrow_keyword = "모레" in compact

    weekday_date = _parse_weekday_date(raw, today)

    start_date: Optional[date] = None
    end_date: Optional[date] = None
    has_date_range = False

    if len(abs_dates) >= 2:
        start_date = abs_dates[0]
        end_date = abs_dates[-1]
        has_date_range = True
    elif len(abs_dates) == 1:
        start_date = end_date = abs_dates[0]
        has_date_range = True
    elif is_day_after_tomorrow_keyword:
        start_date = end_date = today + timedelta(days=2)
        has_date_range = True
    elif is_tomorrow_keyword:
        start_date = end_date = today + timedelta(days=1)
        has_date_range = True
    elif is_today_keyword or is_immediate_keyword:
        start_date = end_date = today
        has_date_range = True
    elif weekday_date is not None:
        start_date = end_date = weekday_date
        has_date_range = True

    time_mentions = _parse_time_mentions(raw)
    start_time: Optional[dtime] = None
    end_time: Optional[dtime] = None

    if len(time_mentions) >= 2:
        start_time = time_mentions[0][0]
        end_time = time_mentions[-1][0]
    elif len(time_mentions) == 1:
        start_time = time_mentions[0][0]

    is_today_request = bool(
        (start_date == today and end_date == today)
        or is_today_keyword
        or is_immediate_keyword
    )

    use_now_if_missing = False
    if is_immediate_keyword:
        use_now_if_missing = True
    elif is_today_request and start_time is None:
        use_now_if_missing = True

    if start_date and end_date and (end_date - start_date).days >= 3:
        end_date = start_date + timedelta(days=2)

    dt = DateTimeConstraint(
        has_date_range=has_date_range,
        start_date=start_date,
        end_date=end_date,
        start_time=start_time,
        end_time=end_time,
        use_now_if_missing=use_now_if_missing,
    )

    for key, value in {
        "is_today_request": is_today_request,
        "is_immediate_request": is_immediate_keyword,
        "trip_days": _compute_trip_days(start_date, end_date),
        "raw_query": raw,
    }.items():
        try:
            setattr(dt, key, value)
        except Exception:
            pass

    return dt


def is_open_at(day_info: Dict[str, Any], at_time: dtime) -> bool:
    if not day_info or day_info.get("is_closed"):
        return False

    open_t = day_info.get("open")
    close_t = day_info.get("close")
    break_start = day_info.get("break_start")
    break_end = day_info.get("break_end")
    last_order_t = day_info.get("last_order") or close_t

    if not open_t or not close_t:
        return False

    if at_time < open_t:
        return False
    if at_time > last_order_t:
        return False

    if break_start and break_end and break_start <= at_time < break_end:
        return False

    return True

def _compute_trip_days(start_date: Optional[date], end_date: Optional[date]) -> int:
    if not start_date and not end_date:
        return 1
    if start_date and not end_date:
        return 1
    if end_date and not start_date:
        return 1
    if not start_date or not end_date:
        return 1
    return max(1, (end_date - start_date).days + 1)


def get_trip_days(constraint: DateTimeConstraint) -> int:
    trip_days = getattr(constraint, "trip_days", None)
    if isinstance(trip_days, int) and trip_days > 0:
        return min(trip_days, 3)
    return min(
        _compute_trip_days(
            getattr(constraint, "start_date", None),
            getattr(constraint, "end_date", None),
        ),
        3,
    )


def is_open_at(day_info: Dict[str, Any], at_time: dtime) -> bool:
    if not day_info or day_info.get("is_closed"):
        return False

    open_t = day_info.get("open")
    close_t = day_info.get("close")
    break_start = day_info.get("break_start")
    break_end = day_info.get("break_end")
    last_order_t = day_info.get("last_order") or close_t

    if not open_t or not close_t:
        return False

    if at_time < open_t:
        return False
    if at_time > last_order_t:
        return False

    if break_start and break_end and break_start <= at_time < break_end:
        return False

    return True


def get_visit_day_info(
    bakery_name: str,
    business_hours_index: Dict[str, Dict[int, Dict[str, Any]]],
    visit_date: date,
) -> Optional[Dict[str, Any]]:
    weekly = business_hours_index.get(bakery_name)
    if not weekly:
        return None
    return weekly.get(visit_date.weekday())


def can_visit_at(
    bakery_name: str,
    business_hours_index: Dict[str, Dict[int, Dict[str, Any]]],
    visit_date: date,
    arrival_minutes: int,
    stay_minutes: int,
) -> Tuple[bool, Optional[int], Optional[int], Optional[Dict[str, Any]]]:
    """
    return:
    - feasible
    - adjusted_arrival_minutes
    - depart_minutes
    - day_info
    """
    day_info = get_visit_day_info(bakery_name, business_hours_index, visit_date)
    if not day_info or day_info.get("is_closed"):
        return False, None, None, day_info

    open_t = day_info.get("open")
    close_t = day_info.get("close")
    break_start = day_info.get("break_start")
    break_end = day_info.get("break_end")
    last_order_t = day_info.get("last_order") or close_t

    if not open_t or not close_t:
        return False, None, None, day_info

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

    if arrival > last_order_min:
        return False, None, None, day_info
    if depart > close_min:
        return False, None, None, day_info

    return True, arrival, depart, day_info


def is_available_in_period(
    bakery: Dict[str, Any],
    business_hours_index: Dict[str, Dict[int, Dict[str, Any]]],
    constraint: DateTimeConstraint,
) -> bool:
    name = bakery.get("name") or bakery.get("slug_en") or ""
    if not name:
        return True

    weekly = business_hours_index.get(name)
    if not weekly:
        # 영업시간 데이터 없음 → 가용 여부 알 수 없으므로 허용
        return True

    start_date = getattr(constraint, "start_date", None)
    end_date = getattr(constraint, "end_date", None)
    start_time = getattr(constraint, "start_time", None)
    end_time = getattr(constraint, "end_time", None)

    if not start_date and not end_date:
        today = datetime.now().date()
        day_info = weekly.get(today.weekday())
        if not day_info:
            # 해당 요일 데이터 없음 → 허용 (데이터 미비로 탈락시키지 않음)
            return True
        if day_info.get("is_closed"):
            return False
        return True

    if start_date and not end_date:
        end_date = start_date
    if end_date and not start_date:
        start_date = end_date

    current = start_date
    while current and end_date and current <= end_date:
        day_info = weekly.get(current.weekday())
        if day_info and not day_info.get("is_closed"):
            if start_time or end_time:
                open_t = day_info.get("open")
                close_t = day_info.get("close")
                last_t = day_info.get("last_order") or close_t
                if open_t and close_t:
                    if start_time and end_time:
                        if open_t <= end_time and last_t >= start_time:
                            return True
                    elif start_time:
                        if last_t >= start_time:
                            return True
                    elif end_time:
                        if open_t <= end_time:
                            return True
            else:
                return True
        current += timedelta(days=1)

    return False


def compute_day_visit_capacity(trip_days: int) -> int:
    return 8 if trip_days <= 1 else 5