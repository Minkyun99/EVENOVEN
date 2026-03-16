import os
import re
import html
import json
import time
import requests
import datetime
from typing import List, Dict, Any
from dotenv import load_dotenv

load_dotenv()

# API 및 파일 설정
NAVER_CLIENT_ID = os.getenv("NAVER_CLIENT_ID")
NAVER_CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET")
GMS_KEY = os.getenv("GMS_KEY")
BASE_JSON_PATH = "base_keywords.json" # 기존 키워드 파일 경로

BLOG_API_URL = "https://openapi.naver.com/v1/search/blog.json"
TREND_API_URL = "https://openapi.naver.com/v1/datalab/search"
GEMINI_URL = f"https://gms.ssafy.io/gmsapi/generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent?key={GMS_KEY}"

DISCOVERY_QUERIES = ["요즘 유행 빵", "SNS 인기 디저트"]
TREND_THRESHOLD = 50

# ==========================================
# 0. Base Keywords 로드 함수
# ==========================================
def load_base_keywords(path: str) -> Dict[str, Any]:
    """base_keywords.json 파일을 읽어와서 딕셔너리와 세트로 반환합니다."""
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                base_data = json.load(f)
            
            # 빠른 검색을 위해 모든 값을 하나의 set으로 통합
            all_set = set()
            for key in ["menu", "taste", "texture", "topping", "store"]:
                all_set.update(base_data.get(key, []))
            
            print(f"[설정] {path} 로드 완료 (기존 키워드 {len(all_set)}개 발견)")
            return base_data, all_set
        else:
            print(f"[경고] {path} 파일이 없습니다. 빈 리스트로 시작합니다.")
            return {}, set()
    except Exception as e:
        print(f"[오류] 파일 읽기 중 에러 발생: {e}")
        return {}, set()

def clean_text(text: str) -> str:
    if not text: return ""
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[^0-9A-Za-z가-힣\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()

# 1. 블로그 데이터 수집
def collect_blog_data() -> List[str]:
    print("\n[Step 1] 네이버 블로그 데이터 수집 시작...")
    headers = {"X-Naver-Client-Id": NAVER_CLIENT_ID, "X-Naver-Client-Secret": NAVER_CLIENT_SECRET}
    collected_texts = []
    for q in DISCOVERY_QUERIES:
        try:
            res = requests.get(BLOG_API_URL, headers=headers, params={"query": q, "display": 50})
            if res.status_code == 200:
                items = res.json().get('items', [])
                for i in items:
                    collected_texts.append(clean_text(i.get('title', '') + " " + i.get('description', '')))
        except Exception as e: print(f" ! 수집 오류: {e}")
    return collected_texts

# 2. Gemini 키워드 추출
def extract_with_gemini_chunked(all_texts: List[str], base_set: set) -> Dict[str, Any]:
    print("\n[Step 2] Gemini AI 키워드 분석 및 신규 후보 추출...")
    final_result = {"menu": [], "taste": [], "texture": [], "topping": [], "store": []}
    
    # AI에게 전달할 기존 단어 예시 (상위 50개만)
    exclude_sample = ", ".join(list(base_set)[:50]) 

    chunk_size = 25
    for i in range(0, len(all_texts), chunk_size):
        chunk = all_texts[i:i + chunk_size]
        combined_chunk = "\n".join(chunk)
        
        prompt = f"""
        베이커리 트렌드 분석가로서 텍스트에서 '새로운' 키워드를 추출하세요.
        [제외 대상]
        {exclude_sample} 등 이미 널리 알려진 키워드는 절대 포함하지 마세요.

        - menu 필드에는 '크루키', '두바이소금빵' 같은 구체적인 메뉴만 넣으세요.
        - store 필드에는 '아늑한', '주차가능', '사진잘나옴' 등 매장 특징을 넣으세요.
        - store에 매장명과 지역명이 들어가면 안 됩니다.
        - taste 필드에는 빵의 맛과 관련된 키워드를 넣으세요.
        - texture 필드에는 빵의 식감과 관련된 키워드를 넣으세요.
        - topping 필드에는 빵에 들어가는 크림이나 과일 등의 토핑 종류에 대해 넣으세요.
        - 결과는 반드시 JSON 형식을 지키고, 데이터가 없으면 []를 반환하세요.
        
        [추출 기준]
        {{ "menu": [], "taste": [], "texture": [], "topping": [], "store": [] }}
        데이터가 없으면 빈 리스트를 반환하고, 반드시 JSON 형식만 응답하세요.
        
        텍스트: {combined_chunk}
        """
        
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"response_mime_type": "application/json"}
        }
        
        try:
            resp = requests.post(GEMINI_URL, headers={"Content-Type": "application/json"}, json=payload)
            chunk_json = json.loads(resp.json()['candidates'][0]['content']['parts'][0]['text'])
            if isinstance(chunk_json, list): chunk_json = chunk_json[0]
            
            for key in final_result.keys():
                # 코드 레벨 중복 필터링
                new_items = [item for item in chunk_json.get(key, []) if item not in base_set]
                final_result[key].extend(new_items)
            
            print(f"  - ({i//chunk_size + 1}회차) 진행 중...")
            time.sleep(1)
        except: continue

    for k in final_result:
        final_result[k] = list(set([str(item).strip() for item in final_result[k] if item]))
    return final_result

# 3. 네이버 트렌드 검증
def filter_by_trend(extracted_json: Dict[str, Any], base_set: set) -> Dict[str, Any]:
    stop_words = ["빵", "케이크", "디저트", "맛집", "카페", "베이커리", "추천"]
    menu_keywords = [m for m in extracted_json.get("menu", []) if len(m) > 1 and m not in stop_words and m not in base_set]
    
    print(f"\n[Step 3] 트렌드 검증 시작 (대상: {len(menu_keywords)}개)")
    
    headers = {"X-Naver-Client-Id": NAVER_CLIENT_ID, "X-Naver-Client-Secret": NAVER_CLIENT_SECRET, "Content-Type": "application/json"}
    end_date = datetime.date.today().strftime("%Y-%m-%d")
    start_date = (datetime.date.today() - datetime.timedelta(days=7)).strftime("%Y-%m-%d")
    valid_menu = []

    for i in range(0, len(menu_keywords), 5):
        chunk = menu_keywords[i:i+5]
        body = {"startDate": start_date, "endDate": end_date, "timeUnit": "week", "keywordGroups": [{"groupName": kw, "keywords": [kw]} for kw in chunk]}

        for retry in range(3):
            try:
                resp = requests.post(TREND_API_URL, headers=headers, json=body, timeout=10)
                if resp.status_code == 200:
                    results = resp.json().get('results', [])
                    for item in results:
                        data = item.get('data', [])
                        score = data[-1]['ratio'] if data else 0
                        if score >= TREND_THRESHOLD:
                            print(f"    [PASS] {item['title']} ({score:.2f})")
                            valid_menu.append(item['title'])
                    break
                time.sleep(1)
            except: time.sleep(2)
        time.sleep(0.5)

    extracted_json["menu"] = valid_menu
    # 최종 all_keywords 합산 (세트 차집합 활용)
    final_all = []
    for k in ["menu", "taste", "texture", "topping", "store"]:
        final_all.extend(extracted_json.get(k, []))
    extracted_json["all_keywords"] = list(set(final_all) - base_set)

    return extracted_json

# ==========================================
# 메인 실행부
# ==========================================
def main():
    # 0. 기존 키워드 파일 로드
    base_data, base_set = load_base_keywords(BASE_JSON_PATH)

    # 1. 데이터 수집
    raw_texts = collect_blog_data()
    if not raw_texts: return
    
    # 2. 신규 후보 추출 (AI가 base_set을 참고하여 제외함)
    result_json = extract_with_gemini_chunked(raw_texts, base_set)
    
    # 3. 트렌드 검증 및 최종 저장
    final_json = filter_by_trend(result_json, base_set)
    
    with open("new_keyword.json", "w", encoding="utf-8") as f:
        json.dump(final_json, f, ensure_ascii=False, indent=2)
    
    print(f"\n[완료] 신규 키워드 분석 결과가 'new_keyword.json'에 저장되었습니다.")

if __name__ == "__main__":
    main()