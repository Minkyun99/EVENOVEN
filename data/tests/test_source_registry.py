import importlib
import unittest

import main


class SourceRegistryTests(unittest.TestCase):
    def test_available_sources_count(self) -> None:
        self.assertGreaterEqual(len(main.AVAILABLE_SOURCES), 15)

    def test_all_sources_importable(self) -> None:
        for source in sorted(main.AVAILABLE_SOURCES):
            module = importlib.import_module(f"crawler.sources.{source}")
            self.assertTrue(hasattr(module, "run"), msg=f"source={source} missing run()")


if __name__ == "__main__":
    unittest.main()
