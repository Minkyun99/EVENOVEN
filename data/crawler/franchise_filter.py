from __future__ import annotations

import csv
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Set


DEFAULT_ALIAS_MAP: Dict[str, str] = {
    "파리바게트": "파리바게뜨",
    "파리바케트": "파리바게뜨",
    "파리바케뜨": "파리바게뜨",
    "parisbaguette": "파리바게뜨",
    "뚜레주르": "뚜레쥬르",
    "뚜레쥬로": "뚜레쥬르",
    "touslesjours": "뚜레쥬르",
    "이디야커피": "이디야",
    "ediya": "이디야",
    "pariscroissant": "파리크라상",
    "krispykreme": "크리스피크림도넛",
    "cocohodo": "코코호도",
    "rollingpin": "롤링핀",
    "ttobo": "떡보의하루",
}

# Base fallback list for obvious chains. Operator can extend via file/env.
DEFAULT_EXTRA_FRANCHISE_BRANDS: Set[str] = {
    "파리바게뜨",
    "파리크라상",
    "뚜레쥬르",
    "던킨",
    "크리스피크림도넛",
    "노티드",
    "랜디스도넛",
    "브레댄코",
    "앤티앤스",
    "스타벅스",
    "이디야",
    "이디야커피",
    "메가커피",
    "컴포즈커피",
    "빽다방",
    "할리스",
    "투썸플레이스",
    "커피빈",
    "파스쿠찌",
    "탐앤탐스",
    "엔제리너스",
    "카페베네",
    "드롭탑",
    "설빙",
    "배스킨라빈스",
    "공차",
    "아티제",
    "잠바주스",
    "코코호도",
    "롤링핀",
    "떡보의하루",
    "몽블랑제",
    "화이트리에",
    "프랑제리",
    "송사부수제쌀고로케",
    "파리크라상",
    "커피앳웍스",
    "씨티씨커피",
    "4242샌드위치",
}

# Enterprise / big retail operators to exclude even if place name is generic.
DEFAULT_ENTERPRISE_EXCLUDE_KEYWORDS: Set[str] = {
    "풀무원",
    "신세계푸드",
    "신세계",
    "이마트",
    "이마트에브리데이",
    "이마트24",
    "트레이더스",
    "노브랜드",
    "홈플러스",
    "롯데마트",
    "롯데슈퍼",
    "롯데백화점",
    "롯데쇼핑",
    "신세계백화점",
    "현대백화점",
    "nc백화점",
    "ak플라자",
    "코스트코",
    "코스트코홀세일",
    "쿠팡",
    "gs더프레시",
    "농협하나로마트",
    "메가마트",
    "홈플러스익스프레스",
    "홈플러스베이커리",
    "신세계푸드베이커리",
}

# Non-bakery stores that are often misclassified as bakery license records.
DEFAULT_NON_BAKERY_EXCLUDE_KEYWORDS: Set[str] = {
    "pizza",
    "피자",
    "59쌀피자",
    "7번가피자",
    "도미노피자",
    "피자헛",
    "피자스쿨",
    "피자마루",
    "파파존스",
    "미스터피자",
    "반올림피자",
    "피자알볼로",
    "청년피자",
    "빅스타피자",
    "서오릉피자",
    "chicken",
    "치킨",
    "교촌",
    "굽네",
    "네네치킨",
    "처갓집",
    "푸라닭",
    "호식이",
    "자담치킨",
    "노랑통닭",
    "burger",
    "버거",
    "햄버거",
    "맥도날드",
    "버거킹",
    "롯데리아",
    "맘스터치",
    "kfc",
    "subway",
    "서브웨이",
    "핫도그",
    "명랑핫도그",
    "차이나",
    "중국집",
    "분식",
    "떡볶이",
    "김밥",
    "국밥",
    "순대국",
    "족발",
    "보쌈",
    "초밥",
    "스시",
    "우동",
    "라멘",
    "짬뽕",
    "탕수육",
    "마라탕",
    "쌀국수",
    "돈까스",
    "삼겹살",
    "갈비",
    "닭갈비",
    "곱창",
    "해장국",
    "냉면",
}

BRANCH_HINT_KEYWORDS = (
    "지점",
    "본점",
    "호점",
    "직영점",
    "가맹점",
    "점",
    "시",
    "도",
    "군",
    "구",
    "동",
    "읍",
    "면",
    "리",
    "로",
    "길",
    "역",
    "터미널",
)

TRAILING_PAREN_PATTERN = re.compile(r"\(([^)]*)\)\s*$")
SPACED_TRAILING_BRANCH_PATTERN = re.compile(
    r"\s+(?:\d+\s*호점|[0-9a-zA-Z가-힣]{1,24}(?:지점|본점|직영점|가맹점|점))\s*$",
    re.IGNORECASE,
)
COMPACT_BRANCH_SUFFIX_PATTERN = re.compile(
    r"(?:\d+호점|[0-9a-z가-힣]{1,24}(?:지점|본점|직영점|가맹점|점))$",
    re.IGNORECASE,
)
AFFIX_FRAGMENT_PATTERN = re.compile(r"^[0-9a-z가-힣]{1,24}$", re.IGNORECASE)
REGION_SUFFIX_PATTERN = re.compile(r"(?:도|시|군|구|읍|면|동|리|가|로|길|역)$")

CORPORATE_PREFIX_PATTERN = re.compile(
    r"^(?:\(\s*주\s*\)|㈜|주식회사|유한회사|합자회사|합명회사|재단법인|사단법인|협동조합|inc\.?|corp\.?|co\.?\s*,?\s*ltd\.?|llc)\s*",
    re.IGNORECASE,
)
CORPORATE_SUFFIX_PATTERN = re.compile(
    r"\s*(?:\(\s*주\s*\)|㈜|주식회사|유한회사|합자회사|합명회사|재단법인|사단법인|협동조합|inc\.?|corp\.?|co\.?\s*,?\s*ltd\.?|llc)\s*$",
    re.IGNORECASE,
)


def _normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    value = re.sub(r"[^0-9a-z가-힣]+", "", value)
    return value


def _strip_corporate_designator(name: str) -> str:
    value = unicodedata.normalize("NFKC", str(name or "")).strip()
    if not value:
        return value

    for _ in range(4):
        prev = value
        value = CORPORATE_PREFIX_PATTERN.sub("", value).strip()
        value = CORPORATE_SUFFIX_PATTERN.sub("", value).strip()
        value = value.strip("()[]{}., ")
        if value == prev:
            break
    return value


def _looks_like_region_or_branch(text: str) -> bool:
    text = unicodedata.normalize("NFKC", str(text or "")).strip()
    if not text:
        return False

    if any(k in text for k in BRANCH_HINT_KEYWORDS):
        return True

    compact = re.sub(r"\s+", "", text)
    if REGION_SUFFIX_PATTERN.search(compact):
        return True
    if re.fullmatch(r"[a-zA-Z]{1,8}", compact):
        return True
    if re.fullmatch(r"\d{1,4}", compact):
        return True

    return False


def _strip_parenthetical_branch_suffix(name: str) -> str:
    value = str(name or "").strip()
    if not value:
        return value

    while True:
        match = TRAILING_PAREN_PATTERN.search(value)
        if not match:
            break
        if not _looks_like_region_or_branch(match.group(1)):
            break
        value = value[: match.start()].strip()

    return value


def _strip_branch_suffix(name: str) -> str:
    value = _strip_parenthetical_branch_suffix(name)
    if not value:
        return value

    for _ in range(4):
        prev = value
        value = SPACED_TRAILING_BRANCH_PATTERN.sub("", value).strip()
        value = COMPACT_BRANCH_SUFFIX_PATTERN.sub("", value).strip()
        if value == prev:
            break

    return value


def _normalize_alias_map(alias_map: Dict[str, str] | None) -> Dict[str, str]:
    raw = alias_map or DEFAULT_ALIAS_MAP
    out: Dict[str, str] = {}
    for key, value in raw.items():
        k = _normalize_text(key)
        v = _normalize_text(value)
        if k and v:
            out[k] = v
    return out


def _apply_alias_to_text(norm: str, alias_map_norm: Dict[str, str]) -> str:
    if not norm:
        return norm

    for src, dst in sorted(alias_map_norm.items(), key=lambda x: len(x[0]), reverse=True):
        if src and src in norm:
            norm = norm.replace(src, dst)
    return norm


def _is_branch_suffix_fragment(fragment: str) -> bool:
    if not fragment:
        return False
    if re.fullmatch(r"\d+호점", fragment):
        return True
    if fragment.endswith("지점") and len(fragment) > 2:
        return True
    if fragment.endswith("본점") and len(fragment) > 2:
        return True
    if fragment.endswith("직영점") and len(fragment) > 3:
        return True
    if fragment.endswith("가맹점") and len(fragment) > 3:
        return True
    if fragment.endswith("점") and len(fragment) > 1:
        return True
    return False


def _is_affix_fragment(fragment: str) -> bool:
    if fragment == "":
        return True
    return bool(AFFIX_FRAGMENT_PATTERN.fullmatch(fragment))


def _is_plausible_brand_affix(fragment: str) -> bool:
    if fragment == "":
        return True
    if not _is_affix_fragment(fragment):
        return False
    if _is_branch_suffix_fragment(fragment):
        return True
    if _looks_like_region_or_branch(fragment):
        return True
    if re.search(r"\d", fragment):
        return True
    return len(fragment) <= 8


def _iter_seed_probe_texts(place: str | Mapping[str, Any]) -> List[str]:
    if isinstance(place, str):
        return [place]

    probes: List[str] = []

    def add(value: Any) -> None:
        if isinstance(value, str):
            text = value.strip()
            if text:
                probes.append(text)

    for key in ("name", "district", "road_address", "jibun_address", "category"):
        add(place.get(key))

    raw = place.get("raw")
    if isinstance(raw, Mapping):
        for key in (
            "사업장명",
            "업소명",
            "상호명",
            "도로명주소",
            "지번주소",
            "소재지전체주소",
            "소재지도로명주소",
            "소재지지번주소",
        ):
            add(raw.get(key))

    return probes


DEFAULT_ALIAS_MAP_NORMALIZED = _normalize_alias_map(DEFAULT_ALIAS_MAP)


def canonical_brand_name(name: str, alias_map: Dict[str, str] | None = None) -> str:
    alias_map_norm = DEFAULT_ALIAS_MAP_NORMALIZED if alias_map is None else _normalize_alias_map(alias_map)
    stripped = _strip_branch_suffix(_strip_corporate_designator(name))
    norm = _normalize_text(stripped)
    return _apply_alias_to_text(norm, alias_map_norm)


def _decode_bytes(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("latin1", errors="replace")


def _load_lines(path: str) -> List[str]:
    with open(path, "rb") as f:
        text = _decode_bytes(f.read())
    return [line.strip() for line in text.splitlines() if line.strip()]


def _from_json(path: str) -> Set[str]:
    with open(path, "rb") as f:
        data = json.loads(_decode_bytes(f.read()))

    out: Set[str] = set()
    if isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                out.add(item)
            elif isinstance(item, dict):
                for key in ["brand", "name", "영업표지", "브랜드명", "franchise_brand", "keyword"]:
                    value = item.get(key)
                    if isinstance(value, str) and value.strip():
                        out.add(value.strip())
                        break
    elif isinstance(data, dict):
        for key in ["brands", "items", "data"]:
            value = data.get(key)
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, str):
                        out.add(item)
                    elif isinstance(item, dict):
                        for k in ["brand", "name", "영업표지", "브랜드명", "franchise_brand", "keyword"]:
                            vv = item.get(k)
                            if isinstance(vv, str) and vv.strip():
                                out.add(vv.strip())
                                break
    return out


def _from_csv(path: str) -> Set[str]:
    rows = _load_lines(path)
    if not rows:
        return set()

    out: Set[str] = set()
    reader = csv.DictReader(rows)
    for row in reader:
        if not isinstance(row, dict):
            continue

        found = False
        for key in ["brand", "name", "영업표지", "브랜드명", "franchise_brand", "keyword"]:
            for actual_key, value in row.items():
                if _normalize_text(actual_key) == _normalize_text(key):
                    if isinstance(value, str) and value.strip():
                        out.add(value.strip())
                        found = True
                        break
            if found:
                break
    return out


def load_brand_list(path: str) -> Set[str]:
    if not path or not os.path.exists(path):
        return set()

    lower = path.lower()
    if lower.endswith(".json"):
        return _from_json(path)
    if lower.endswith(".csv"):
        return _from_csv(path)

    return set(_load_lines(path))


@dataclass
class FranchiseFilter:
    enabled: bool
    franchise_brands: Set[str]
    whitelist_brands: Set[str]
    enterprise_exclude_keywords: Set[str] = field(default_factory=lambda: set(DEFAULT_ENTERPRISE_EXCLUDE_KEYWORDS))
    non_bakery_exclude_keywords: Set[str] = field(default_factory=lambda: set(DEFAULT_NON_BAKERY_EXCLUDE_KEYWORDS))
    alias_map: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_ALIAS_MAP))
    normalized_franchise_brands: Set[str] = field(init=False)
    normalized_whitelist_brands: Set[str] = field(init=False)
    normalized_enterprise_keywords: Set[str] = field(init=False)
    normalized_non_bakery_keywords: Set[str] = field(init=False)
    normalized_alias_map: Dict[str, str] = field(init=False)

    def __post_init__(self) -> None:
        self.normalized_alias_map = _normalize_alias_map(self.alias_map)
        self.normalized_franchise_brands = self._normalized_set(self.franchise_brands)
        self.normalized_whitelist_brands = self._normalized_set(self.whitelist_brands)
        self.normalized_enterprise_keywords = self._normalized_keyword_set(self.enterprise_exclude_keywords)
        self.normalized_non_bakery_keywords = self._normalized_keyword_set(self.non_bakery_exclude_keywords)

    @classmethod
    def from_env(cls, data_root: str, logger: Any | None = None) -> "FranchiseFilter":
        enabled = os.getenv("FRANCHISE_FILTER_ENABLED", "1") == "1"

        brand_path = os.getenv(
            "FRANCHISE_BRANDS_PATH",
            os.path.join(data_root, "reference", "ftc_franchise_brands.txt"),
        )
        whitelist_path = os.getenv(
            "FRANCHISE_WHITELIST_PATH",
            os.path.join(data_root, "reference", "franchise_whitelist.txt"),
        )
        extra_brand_path = os.getenv(
            "FRANCHISE_BRANDS_EXTRA_PATH",
            os.path.join(data_root, "reference", "franchise_brands_extra.txt"),
        )
        enterprise_path = os.getenv(
            "ENTERPRISE_EXCLUDE_KEYWORDS_PATH",
            os.path.join(data_root, "reference", "enterprise_exclude_keywords.txt"),
        )
        non_bakery_path = os.getenv(
            "NON_BAKERY_EXCLUDE_KEYWORDS_PATH",
            os.path.join(data_root, "reference", "non_bakery_exclude_keywords.txt"),
        )

        brands = set(DEFAULT_EXTRA_FRANCHISE_BRANDS)
        brands.update(load_brand_list(brand_path))
        brands.update(load_brand_list(extra_brand_path))
        whitelist = load_brand_list(whitelist_path)

        enterprise = set(DEFAULT_ENTERPRISE_EXCLUDE_KEYWORDS)
        enterprise.update(load_brand_list(enterprise_path))
        non_bakery = set(DEFAULT_NON_BAKERY_EXCLUDE_KEYWORDS)
        non_bakery.update(load_brand_list(non_bakery_path))

        env_brands = [x.strip() for x in os.getenv("FRANCHISE_BRANDS", "").split(",") if x.strip()]
        env_extra_brands = [x.strip() for x in os.getenv("FRANCHISE_BRANDS_EXTRA", "").split(",") if x.strip()]
        env_whitelist = [x.strip() for x in os.getenv("FRANCHISE_WHITELIST", "").split(",") if x.strip()]
        env_enterprise = [x.strip() for x in os.getenv("ENTERPRISE_EXCLUDE_KEYWORDS", "").split(",") if x.strip()]
        env_non_bakery = [x.strip() for x in os.getenv("NON_BAKERY_EXCLUDE_KEYWORDS", "").split(",") if x.strip()]

        brands.update(env_brands)
        brands.update(env_extra_brands)
        whitelist.update(env_whitelist)
        enterprise.update(env_enterprise)
        non_bakery.update(env_non_bakery)

        if logger:
            logger.info(
                "franchise filter init enabled=%s brand_count=%s whitelist_count=%s enterprise_count=%s non_bakery_count=%s",
                enabled,
                len(brands),
                len(whitelist),
                len(enterprise),
                len(non_bakery),
            )

        return cls(
            enabled=enabled,
            franchise_brands=brands,
            whitelist_brands=whitelist,
            enterprise_exclude_keywords=enterprise,
            non_bakery_exclude_keywords=non_bakery,
        )

    def _normalized_set(self, values: Iterable[str]) -> Set[str]:
        out = set()
        for value in values:
            norm = canonical_brand_name(value, alias_map=self.normalized_alias_map)
            if norm:
                out.add(norm)
        return out

    def _normalized_keyword_set(self, values: Iterable[str]) -> Set[str]:
        out = set()
        for value in values:
            norm = _apply_alias_to_text(_normalize_text(value), self.normalized_alias_map)
            if not norm:
                continue
            # Guardrail: avoid ultra-short / numeric tokens causing broad false positives.
            if len(norm) < 2:
                continue
            if norm.isdigit():
                continue
            out.add(norm)
        return out

    def _normalize_place_name(self, place_name: str) -> str:
        base = _strip_parenthetical_branch_suffix(_strip_corporate_designator(place_name))
        norm = _normalize_text(base)
        return _apply_alias_to_text(norm, self.normalized_alias_map)

    def _matches_brand_or_branch(self, place_norm: str, brand_norm: str, strict_short: bool = False) -> bool:
        if not place_norm or not brand_norm:
            return False

        if place_norm == brand_norm:
            return True

        if strict_short and len(brand_norm) <= 3:
            if place_norm.startswith(brand_norm):
                return _is_branch_suffix_fragment(place_norm[len(brand_norm) :])
            if place_norm.endswith(brand_norm):
                return _is_branch_suffix_fragment(place_norm[: len(place_norm) - len(brand_norm)])
            return False

        if place_norm.startswith(brand_norm):
            suffix = place_norm[len(brand_norm) :]
            if _is_plausible_brand_affix(suffix):
                return True

        if place_norm.endswith(brand_norm):
            prefix = place_norm[: len(place_norm) - len(brand_norm)]
            if _is_plausible_brand_affix(prefix):
                return True

        start = place_norm.find(brand_norm)
        while start != -1:
            prefix = place_norm[:start]
            suffix = place_norm[start + len(brand_norm) :]
            if _is_affix_fragment(prefix) and _is_affix_fragment(suffix):
                if _is_plausible_brand_affix(prefix) or _is_plausible_brand_affix(suffix):
                    return True
            start = place_norm.find(brand_norm, start + 1)

        return False

    def _matches_enterprise_keyword(self, place: str | Mapping[str, Any]) -> bool:
        if not self.normalized_enterprise_keywords:
            return False

        for text in _iter_seed_probe_texts(place):
            norm = _apply_alias_to_text(_normalize_text(text), self.normalized_alias_map)
            if not norm:
                continue
            for keyword in self.normalized_enterprise_keywords:
                if keyword and keyword in norm:
                    return True
        return False

    def _matches_non_bakery_keyword(self, place: str | Mapping[str, Any]) -> bool:
        if not self.normalized_non_bakery_keywords:
            return False

        for text in _iter_seed_probe_texts(place):
            norm = _apply_alias_to_text(_normalize_text(text), self.normalized_alias_map)
            if not norm:
                continue
            for keyword in self.normalized_non_bakery_keywords:
                if keyword and keyword in norm:
                    return True
        return False

    def is_franchise(self, place: str | Mapping[str, Any]) -> bool:
        if not self.enabled:
            return False

        place_name = place if isinstance(place, str) else str(place.get("name") or "")
        target = self._normalize_place_name(place_name)
        if target:
            for white in self.normalized_whitelist_brands:
                if self._matches_brand_or_branch(target, white, strict_short=True):
                    return False

            for brand in self.normalized_franchise_brands:
                if self._matches_brand_or_branch(target, brand):
                    return True

        if self._matches_enterprise_keyword(place):
            return True
        return self._matches_non_bakery_keyword(place)
