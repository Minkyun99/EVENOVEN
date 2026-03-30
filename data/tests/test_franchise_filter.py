import os
import tempfile
import unittest
from unittest.mock import patch

from crawler.franchise_filter import FranchiseFilter, canonical_brand_name


class FranchiseFilterTests(unittest.TestCase):
    def test_canonical_brand_name_strips_branch_suffix(self) -> None:
        self.assertEqual(canonical_brand_name("뚜레쥬르 대전본점"), "뚜레쥬르")
        self.assertEqual(canonical_brand_name("파리바게트 둔산점"), "파리바게뜨")
        self.assertEqual(canonical_brand_name("브랜드명(강남점)"), "브랜드명")

    def test_canonical_brand_name_handles_corporate_and_typo(self) -> None:
        self.assertEqual(canonical_brand_name("(주)파리바케트 미아점"), "파리바게뜨")
        self.assertEqual(canonical_brand_name("㈜파리크라상 서울역점"), "파리크라상")

    def test_compact_branch_suffix_is_filtered(self) -> None:
        ff = FranchiseFilter(enabled=True, franchise_brands={"파리바게뜨"}, whitelist_brands=set())
        self.assertTrue(ff.is_franchise("파리바게뜨동화마을점"))
        self.assertTrue(ff.is_franchise("파리바게트동화마을점"))
        self.assertFalse(ff.is_franchise("동네빵집동화마을점"))

    def test_variant_notation_is_filtered(self) -> None:
        ff = FranchiseFilter(enabled=True, franchise_brands={"파리바게뜨"}, whitelist_brands=set())
        self.assertTrue(ff.is_franchise("봉명파리바게뜨"))
        self.assertTrue(ff.is_franchise("파리바게뜨 청주IP"))

    def test_typo_and_corporate_notation_is_filtered(self) -> None:
        ff = FranchiseFilter(enabled=True, franchise_brands={"파리바게뜨", "파리크라상"}, whitelist_brands=set())
        self.assertTrue(ff.is_franchise("파리바케뜨광장힐스테이트점"))
        self.assertTrue(ff.is_franchise("파리바케트 미아 영훈점"))
        self.assertTrue(ff.is_franchise("(주)파리크라상 서울역점"))

    def test_short_whitelist_token_does_not_disable_matching(self) -> None:
        ff = FranchiseFilter(enabled=True, franchise_brands={"파리바게뜨"}, whitelist_brands={"B&C"})
        self.assertTrue(ff.is_franchise("파리바게트 상암MBC"))

    def test_enterprise_keyword_in_address_is_filtered(self) -> None:
        ff = FranchiseFilter(
            enabled=True,
            franchise_brands=set(),
            whitelist_brands=set(),
            enterprise_exclude_keywords={"이마트", "홈플러스", "풀무원"},
        )
        place = {
            "name": "블랑제리용산점",
            "road_address": "서울특별시 용산구 한강대로23길 55, 지하2층 (한강로3가, 이마트)",
            "jibun_address": "서울특별시 용산구 한강로3가 40-999 이마트 지하2층",
        }
        self.assertTrue(ff.is_franchise(place))

    def test_non_bakery_keyword_is_filtered(self) -> None:
        ff = FranchiseFilter(
            enabled=True,
            franchise_brands=set(),
            whitelist_brands=set(),
            non_bakery_exclude_keywords={"피자", "pizza", "치킨"},
        )
        self.assertTrue(ff.is_franchise({"name": "피자마루"}))
        self.assertTrue(ff.is_franchise({"name": "GOOD PIZZA"}))
        self.assertTrue(ff.is_franchise({"name": "교촌치킨"}))
        self.assertFalse(ff.is_franchise({"name": "동네빵집"}))

    def test_non_bakery_numeric_token_false_positive_is_blocked(self) -> None:
        ff = FranchiseFilter(
            enabled=True,
            franchise_brands=set(),
            whitelist_brands=set(),
            non_bakery_exclude_keywords={"7pizza", "59pizza"},
        )
        self.assertFalse(ff.is_franchise({"name": "gomidang", "road_address": "jongro 57"}))
        self.assertTrue(ff.is_franchise({"name": "7pizza store"}))

    def test_ediya_short_name_is_filtered(self) -> None:
        ff = FranchiseFilter(enabled=True, franchise_brands={"이디야"}, whitelist_brands=set())
        self.assertTrue(ff.is_franchise("이디야양평군청사거리점"))

    def test_whitelist_overrides_franchise_brand(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ref_dir = os.path.join(td, "reference")
            os.makedirs(ref_dir, exist_ok=True)

            with open(os.path.join(ref_dir, "ftc_franchise_brands.txt"), "w", encoding="utf-8") as f:
                f.write("성심당\n뚜레쥬르\n")
            with open(os.path.join(ref_dir, "franchise_whitelist.txt"), "w", encoding="utf-8") as f:
                f.write("성심당\n")

            ff = FranchiseFilter.from_env(data_root=td)
            self.assertTrue(ff.is_franchise("뚜레쥬르둔산점"))
            self.assertFalse(ff.is_franchise("성심당대전본점"))

    def test_from_env_loads_extra_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ref_dir = os.path.join(td, "reference")
            os.makedirs(ref_dir, exist_ok=True)

            brand_path = os.path.join(ref_dir, "ftc_franchise_brands.txt")
            whitelist_path = os.path.join(ref_dir, "franchise_whitelist.txt")
            extra_path = os.path.join(ref_dir, "franchise_brands_extra.txt")
            enterprise_path = os.path.join(ref_dir, "enterprise_exclude_keywords.txt")
            non_bakery_path = os.path.join(ref_dir, "non_bakery_exclude_keywords.txt")

            with open(brand_path, "w", encoding="utf-8") as f:
                f.write("\n")
            with open(whitelist_path, "w", encoding="utf-8") as f:
                f.write("\n")
            with open(extra_path, "w", encoding="utf-8") as f:
                f.write("테스트체인\n")
            with open(enterprise_path, "w", encoding="utf-8") as f:
                f.write("홈플러스\n")
            with open(non_bakery_path, "w", encoding="utf-8") as f:
                f.write("피자\n")

            with patch.dict(
                os.environ,
                {
                    "FRANCHISE_BRANDS_PATH": brand_path,
                    "FRANCHISE_WHITELIST_PATH": whitelist_path,
                    "FRANCHISE_BRANDS_EXTRA_PATH": extra_path,
                    "ENTERPRISE_EXCLUDE_KEYWORDS_PATH": enterprise_path,
                    "NON_BAKERY_EXCLUDE_KEYWORDS_PATH": non_bakery_path,
                },
                clear=False,
            ):
                ff = FranchiseFilter.from_env(data_root=td)

            self.assertTrue(ff.is_franchise("테스트체인강남점"))
            self.assertTrue(ff.is_franchise({"name": "동네빵집", "road_address": "서울 홈플러스 1층"}))
            self.assertTrue(ff.is_franchise({"name": "동네피자집"}))

    def test_requested_feedback_samples_are_filtered(self) -> None:
        ff = FranchiseFilter.from_env(data_root=os.path.join(os.path.dirname(__file__), "..", "data"))
        self.assertTrue(ff.is_franchise({"name": "코코호도 동대문점"}))
        self.assertTrue(ff.is_franchise({"name": "롤링핀 DDP점"}))
        self.assertTrue(ff.is_franchise({"name": "떡보의하루"}))
        self.assertTrue(ff.is_franchise({"name": "몽블랑제 상봉점"}))
        self.assertTrue(ff.is_franchise({"name": "화이트리에 외대역점"}))
        self.assertTrue(ff.is_franchise({"name": "홈플러스익스프레스"}))
        self.assertTrue(ff.is_franchise({"name": "코스트코홀세일"}))
        self.assertTrue(ff.is_franchise({"name": "명랑핫도그"}))
        self.assertTrue(ff.is_franchise({"name": "차이나 짱나라"}))


if __name__ == "__main__":
    unittest.main()
