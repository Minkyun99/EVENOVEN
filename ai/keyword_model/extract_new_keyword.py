# -*- coding: utf-8 -*-
"""
최근/과거 블로그 데이터를 비교해서
신상 빵/디저트 키워드 후보를 추출하는 코드

개선 사항
1) 2~4어절 복합 표현 우선 추출
2) 일반 서술어/형용사 제거 강화
3) 긴 표현(예: 상하이 버터떡)을 짧은 표현(상하이, 버터떡)보다 우선
4) 과거 문서 수집 시 날짜 범위까지 페이지를 내려가며 탐색
5) 최근/과거 비교 점수 + 복합 구문 가산점 반영
"""

import os
import re
import html
import json
import time
import math
import datetime
import requests
from collections import defaultdict
from typing import List, Dict, Any, Set


# =========================
# NAVER API 설정
# =========================
CLIENT_ID = os.getenv("NAVER_CLIENT_ID", "vKMqb3RfF2_l5OTzi40C")
CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET", "QreomxBmNW")

BLOG_API_URL = "https://openapi.naver.com/v1/search/blog.json"

HEADERS = {
    "X-Naver-Client-Id": CLIENT_ID,
    "X-Naver-Client-Secret": CLIENT_SECRET,
}

# =========================
# 기간 설정
# =========================
TODAY = datetime.date.today().strftime("%Y%m%d")

RECENT_START = "20260101"
RECENT_END = TODAY

PAST_START = "20250701"
PAST_END = "20251231"

# =========================
# 탐색용 질의
# =========================
DISCOVERY_QUERIES = [
    "요즘 유행 빵",
    "SNS 유행 빵",
    "신상 베이커리 메뉴",
    "요즘 뜨는 디저트",
    "인기 베이커리",
    "카페 인기 디저트",
    "빵 트렌드",
    "디저트 트렌드",
]

# =========================
# 불용어 / 제외어
# =========================
STOPWORDS = {
    "요즘", "유행", "인기", "메뉴", "추천", "정리", "후기", "리뷰", "소개",
    "디저트", "베이커리", "카페", "맛집", "방문", "구매", "내돈내산",
    "서울", "부산", "대전", "성수", "연남", "일산", "파주", "밤리단길",
    "오늘", "이번", "진짜", "정말", "너무", "완전", "같은", "근처",
    "사진", "포장", "가능", "매장", "종류", "리스트", "트렌드", "신상",
    "있는", "있어요", "있고", "였다", "입니다", "그리고", "하지만",
    "바로", "에서", "으로", "까지", "하기", "하는", "했다", "많이",
    "보이는", "먹으러", "다녀왔어요", "먹어봤어요", "먹어봄",
    "sns", "SNS",
    "최근", "특히", "좋은", "많은", "다양한", "있습니다", "함께",
    "가장", "이런", "맛있는", "있어서", "아니라", "뜨는", "핫한",
    "새로운", "직접", "이유", "여행", "브런치", "커피", "대형",
}

ENDING_STOPWORDS = {
    "하는", "되는", "뜨는", "있는", "같은", "좋은", "맛있는",
    "보이는", "특히", "최근", "많은", "다양한", "새로운",
    "입니다", "있습니다", "아니라",
}

TREND_CONTEXT_WORDS = {
    "유행", "신상", "sns", "SNS", "핫", "핫한", "인기", "떠오르는",
    "요즘", "많이", "보이는", "화제", "트렌드"
}

NOISY_PATTERNS = [
    r"내돈내산",
    r"오픈런",
    r"웨이팅",
    r"맛집",
    r"카페",
    r"베이커리",
    r"후기",
    r"리뷰",
    r"추천",
]

# =========================
# 유틸
# =========================
def clean_text(text: str) -> str:
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[\"'“”‘’]+", "", text)
    text = re.sub(r"[^0-9A-Za-z가-힣\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()

def in_range(postdate: str, start_yyyymmdd: str, end_yyyymmdd: str) -> bool:
    return bool(postdate and postdate.isdigit() and start_yyyymmdd <= postdate <= end_yyyymmdd)

def normalize_phrase(phrase: str) -> str:
    phrase = phrase.strip()
    phrase = re.sub(r"\s+", " ", phrase)
    return phrase

def is_bad_token(token: str) -> bool:
    if len(token) < 2:
        return True
    if token in STOPWORDS:
        return True
    if token.isdigit():
        return True
    if token.endswith(("하는", "되는", "스럽다", "하였다", "했다", "하다", "였다")):
        return True
    return False

def is_noisy_phrase(phrase: str) -> bool:
    if len(phrase) < 2:
        return True
    if phrase in STOPWORDS:
        return True
    if phrase.isdigit():
        return True

    for p in NOISY_PATTERNS:
        if re.search(p, phrase, flags=re.IGNORECASE):
            return True

    toks = phrase.split()
    if not toks:
        return True

    if all(tok in STOPWORDS for tok in toks):
        return True

    if toks[-1] in ENDING_STOPWORDS:
        return True

    sw_count = sum(1 for t in toks if t in STOPWORDS)
    if sw_count >= math.ceil(len(toks) / 2):
        return True

    return False

def tokenize_for_phrase_generation(text: str) -> List[str]:
    toks = re.findall(r"[A-Za-z가-힣0-9]+", text)
    toks = [t.strip() for t in toks if len(t.strip()) >= 2]
    return toks

def generate_candidate_phrases(tokens: List[str], min_n: int = 2, max_n: int = 4) -> Set[str]:
    """
    복합 표현 우선:
    2~4어절 구문 후보 생성
    """
    out = set()
    n_tokens = len(tokens)

    for n in range(min_n, max_n + 1):
        for i in range(n_tokens - n + 1):
            chunk = tokens[i:i+n]

            if any(is_bad_token(t) for t in chunk):
                continue

            phrase = normalize_phrase(" ".join(chunk))
            if is_noisy_phrase(phrase):
                continue

            out.add(phrase)

    return out

def has_trend_context(text: str, phrase: str, window_chars: int = 24) -> bool:
    idx = text.find(phrase)
    if idx == -1:
        return False
    left = max(0, idx - window_chars)
    right = min(len(text), idx + len(phrase) + window_chars)
    ctx = text[left:right]
    return any(w.lower() in ctx.lower() for w in TREND_CONTEXT_WORDS)

def phrase_length_bonus(phrase: str) -> float:
    n = len(phrase.split())
    if n == 1:
        return 0.6
    if n == 2:
        return 1.6
    if n == 3:
        return 2.2
    return 2.5


# =========================
# 블로그 수집
# =========================
def search_blog(query: str, display: int = 100, start: int = 1, sort: str = "date") -> Dict[str, Any]:
    params = {
        "query": query,
        "display": display,
        "start": start,
        "sort": sort,
    }
    resp = requests.get(BLOG_API_URL, headers=HEADERS, params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()

def collect_blog_docs(
    queries: List[str],
    start_date: str,
    end_date: str,
    max_pages: int = 20,
    display: int = 100,
    sleep_sec: float = 0.05,
) -> List[Dict[str, Any]]:
    """
    sort=date 기준으로 페이지를 내려가며
    start_date ~ end_date 범위의 문서를 수집한다.
    """
    docs = []
    seen_keys = set()

    for query in queries:
        hit_range_once = False

        for page_idx in range(max_pages):
            start = 1 + page_idx * display
            if start > 1000:
                break

            data = search_blog(query=query, display=display, start=start, sort="date")
            items = data.get("items", [])
            if not items:
                break

            page_dates = []
            added_this_page = 0

            for item in items:
                postdate = item.get("postdate", "")
                if postdate and postdate.isdigit():
                    page_dates.append(postdate)

                if not in_range(postdate, start_date, end_date):
                    continue

                hit_range_once = True

                title = clean_text(item.get("title", ""))
                desc = clean_text(item.get("description", ""))
                blogger = clean_text(item.get("bloggername", ""))
                link = item.get("link", "")

                combined = f"{title} {desc}".strip()
                if not combined:
                    continue

                dedup_key = (link, postdate, title)
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)

                docs.append({
                    "query": query,
                    "postdate": postdate,
                    "title": title,
                    "description": desc,
                    "combined_text": combined,
                    "bloggername": blogger,
                    "link": link,
                })
                added_this_page += 1

            # date 정렬이므로, 페이지 내 가장 오래된 날짜가 start_date보다 작아지면
            # 이미 범위를 충분히 지난 것이라 판단하고 중단
            if page_dates:
                oldest = min(page_dates)
                if oldest < start_date and hit_range_once:
                    break

            # 범위에 한번도 도달하지 못했고, 이미 전부 너무 오래된 경우도 중단
            if page_dates:
                newest = max(page_dates)
                oldest = min(page_dates)

                # 전부 end_date보다 최신이면 더 내려가야 하므로 계속
                # 전부 start_date보다 오래됐는데 아직 범위를 한번도 못 만났다면 중단
                if oldest < start_date and newest < start_date and not hit_range_once:
                    break

            time.sleep(sleep_sec)

    return docs


# =========================
# 후보 통계 계산
# =========================
def build_phrase_stats(docs: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    stats = defaultdict(lambda: {
        "raw_freq": 0,
        "doc_freq": 0,
        "title_hits": 0,
        "bloggers": set(),
        "trend_context_hits": 0,
    })

    for doc in docs:
        text = doc["combined_text"]
        title = doc["title"]
        blogger = doc["bloggername"]

        tokens = tokenize_for_phrase_generation(text)
        phrases = generate_candidate_phrases(tokens, min_n=2, max_n=4)

        seen_in_doc = set()

        for phrase in phrases:
            count_in_doc = text.count(phrase)
            if count_in_doc <= 0:
                count_in_doc = 1

            stats[phrase]["raw_freq"] += count_in_doc

            if phrase not in seen_in_doc:
                stats[phrase]["doc_freq"] += 1
                seen_in_doc.add(phrase)

            if phrase in title:
                stats[phrase]["title_hits"] += 1

            if blogger:
                stats[phrase]["bloggers"].add(blogger)

            if has_trend_context(text, phrase):
                stats[phrase]["trend_context_hits"] += 1

    return stats


# =========================
# 최근/과거 비교 점수
# =========================
def compare_recent_vs_past(
    recent_stats: Dict[str, Dict[str, Any]],
    past_stats: Dict[str, Dict[str, Any]],
    min_recent_docs: int = 2,
) -> List[Dict[str, Any]]:
    candidates = []
    all_phrases = set(recent_stats.keys()) | set(past_stats.keys())

    for phrase in all_phrases:
        r = recent_stats.get(phrase, {})
        p = past_stats.get(phrase, {})

        recent_raw = r.get("raw_freq", 0)
        recent_docs = r.get("doc_freq", 0)
        recent_title = r.get("title_hits", 0)
        recent_bloggers = len(r.get("bloggers", set()))
        recent_trend = r.get("trend_context_hits", 0)

        past_raw = p.get("raw_freq", 0)
        past_docs = p.get("doc_freq", 0)
        past_title = p.get("title_hits", 0)
        past_bloggers = len(p.get("bloggers", set()))

        if recent_docs < min_recent_docs:
            continue

        if len(phrase) > 30:
            continue

        lift_ratio = (recent_docs + 1) / (past_docs + 1)
        raw_lift_ratio = (recent_raw + 1) / (past_raw + 1)
        novelty_bonus = 1.5 if past_docs == 0 else 0.0

        score = (
            recent_docs * 2.5 +
            recent_raw * 0.7 +
            recent_bloggers * 1.8 +
            recent_title * 1.5 +
            recent_trend * 1.2 +
            math.log(lift_ratio + 1) * 6.0 +
            math.log(raw_lift_ratio + 1) * 3.0 +
            phrase_length_bonus(phrase) * 8.0 +
            novelty_bonus -
            past_docs * 1.8 -
            past_raw * 0.4 -
            past_title * 0.5 -
            past_bloggers * 0.8
        )

        candidates.append({
            "phrase": phrase,
            "recent_raw_freq": recent_raw,
            "recent_doc_freq": recent_docs,
            "recent_title_hits": recent_title,
            "recent_blogger_count": recent_bloggers,
            "recent_trend_context_hits": recent_trend,
            "past_raw_freq": past_raw,
            "past_doc_freq": past_docs,
            "past_title_hits": past_title,
            "past_blogger_count": past_bloggers,
            "doc_lift_ratio": round(lift_ratio, 3),
            "raw_lift_ratio": round(raw_lift_ratio, 3),
            "novelty_score": round(score, 3),
        })

    candidates.sort(
        key=lambda x: (
            x["novelty_score"],
            len(x["phrase"].split()),
            x["recent_doc_freq"],
            x["recent_blogger_count"],
            x["recent_raw_freq"],
        ),
        reverse=True
    )
    return candidates


# =========================
# 후처리: 중복 표현 정리
# =========================
def deduplicate_candidates(candidates: List[Dict[str, Any]], top_k: int = 100) -> List[Dict[str, Any]]:
    """
    긴 표현 우선:
    '상하이 버터떡'이 있으면 '상하이', '버터떡'은 후순위 처리
    """
    sorted_candidates = sorted(
        candidates,
        key=lambda x: (
            len(x["phrase"].split()),
            x["novelty_score"],
            x["recent_doc_freq"],
        ),
        reverse=True
    )

    selected = []
    selected_norms = []

    for item in sorted_candidates:
        norm = item["phrase"].replace(" ", "").lower()

        skip = False
        for prev in selected_norms:
            if norm == prev:
                skip = True
                break
            # 이미 더 긴 표현 안에 포함되면 제외
            if norm in prev:
                skip = True
                break

        if skip:
            continue

        selected.append(item)
        selected_norms.append(norm)

        if len(selected) >= top_k:
            break

    selected.sort(key=lambda x: x["novelty_score"], reverse=True)
    return selected


# =========================
# 실행
# =========================
def main():
    if CLIENT_ID == "YOUR_CLIENT_ID" or CLIENT_SECRET == "YOUR_CLIENT_SECRET":
        raise ValueError("NAVER_CLIENT_ID / NAVER_CLIENT_SECRET 환경변수를 설정하세요.")

    print("[1] 최근 문서 수집")
    recent_docs = collect_blog_docs(
        queries=DISCOVERY_QUERIES,
        start_date=RECENT_START,
        end_date=RECENT_END,
        max_pages=10,
        display=100,
    )
    print(f"최근 문서 수: {len(recent_docs)}")

    print("[2] 과거 문서 수집")
    past_docs = collect_blog_docs(
        queries=DISCOVERY_QUERIES,
        start_date=PAST_START,
        end_date=PAST_END,
        max_pages=30,
        display=100,
    )
    print(f"과거 문서 수: {len(past_docs)}")

    print("[3] 구문 통계 생성")
    recent_stats = build_phrase_stats(recent_docs)
    past_stats = build_phrase_stats(past_docs)

    print("[4] 최근/과거 비교")
    compared = compare_recent_vs_past(
        recent_stats=recent_stats,
        past_stats=past_stats,
        min_recent_docs=2,
    )

    print("[5] 중복 정리")
    final_candidates = deduplicate_candidates(compared, top_k=80)

    with open("recent_blog_docs.json", "w", encoding="utf-8") as f:
        json.dump(recent_docs, f, ensure_ascii=False, indent=2)

    with open("past_blog_docs.json", "w", encoding="utf-8") as f:
        json.dump(past_docs, f, ensure_ascii=False, indent=2)

    with open("novel_bread_candidates.json", "w", encoding="utf-8") as f:
        json.dump(final_candidates, f, ensure_ascii=False, indent=2)

    print("\n=== 신상 빵/디저트 후보 TOP 30 ===")
    for row in final_candidates[:30]:
        print(
            f"{row['phrase']:30s} | "
            f"score={row['novelty_score']:7.2f} | "
            f"recent_docs={row['recent_doc_freq']:3d} | "
            f"past_docs={row['past_doc_freq']:3d} | "
            f"bloggers={row['recent_blogger_count']:3d} | "
            f"lift={row['doc_lift_ratio']:6.2f}"
        )

    print("\n저장 파일:")
    print("- recent_blog_docs.json")
    print("- past_blog_docs.json")
    print("- novel_bread_candidates.json")


if __name__ == "__main__":
    main()