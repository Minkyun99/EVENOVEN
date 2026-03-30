import unittest

from crawler.run_all_job import build_plan, flatten_tasks, plan_key, resolve_start_index


class RunAllJobPlanTests(unittest.TestCase):
    def test_flatten_tasks_round_robin(self) -> None:
        plan = [("a", ["m1", "m2"]), ("b", ["m1"]) ]
        tasks = flatten_tasks(plan, sequential=False)
        self.assertEqual(tasks, [("a", "m1"), ("b", "m1"), ("a", "m2")])

    def test_flatten_tasks_sequential(self) -> None:
        plan = [("a", ["m1", "m2"]), ("b", ["m1"]) ]
        tasks = flatten_tasks(plan, sequential=True)
        self.assertEqual(tasks, [("a", "m1"), ("a", "m2"), ("b", "m1")])

    def test_resolve_start_index(self) -> None:
        tasks = [("a", "m1"), ("b", "m1")]
        key = plan_key(part=5, sequential=False, include_community=False, tasks=tasks)

        cp_ok = {"plan_key": key, "next_task_index": 1}
        cp_bad_key = {"plan_key": "other", "next_task_index": 1}
        cp_bad_idx = {"plan_key": key, "next_task_index": 99}

        self.assertEqual(resolve_start_index(cp_ok, key, total=2, no_resume=False), 1)
        self.assertEqual(resolve_start_index(cp_bad_key, key, total=2, no_resume=False), 0)
        self.assertEqual(resolve_start_index(cp_bad_idx, key, total=2, no_resume=False), 0)
        self.assertEqual(resolve_start_index(cp_ok, key, total=2, no_resume=True), 0)


class RunAllJobPlanBuildTests(unittest.TestCase):
    def test_build_plan_default_excludes_community(self) -> None:
        plan = build_plan(include_community=False)
        sources = {s for s, _ in plan}
        self.assertNotIn("dcinside", sources)
        self.assertNotIn("clien", sources)
        self.assertNotIn("ruliweb", sources)

    def test_build_plan_with_community(self) -> None:
        plan = build_plan(include_community=True)
        sources = {s for s, _ in plan}
        self.assertIn("dcinside", sources)
        self.assertIn("clien", sources)
        self.assertIn("ruliweb", sources)


if __name__ == "__main__":
    unittest.main()
