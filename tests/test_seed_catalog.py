import json
from pathlib import Path
import unittest

from infrastructure.stages.backend.seed import declared_seeds, merge, required_values, seed_catalog, seed_feedback


def step(given):
    return {"scenarios": [{"steps": [{"Given": given}]}], "children": []}


GIVEN = "Accounts exist.\nSeed prerequisites (prepared before this scenario):\n- verified accounts: {}"


class SeedCatalogTest(unittest.TestCase):
    def test_variants_of_one_kind_merge_by_key_and_record_identity(self):
        root = {"scenarios": [], "children": [
            step(GIVEN.format(json.dumps({"a": {"email": "a@x", "password": "p"}}))),
            step(GIVEN.format(json.dumps({"b": {"email": "b@x", "password": "p"}}))),
            step("Seed prerequisites (prepared before this scenario):\n- index: "
                 + json.dumps({"questions": [{"title": "T1", "score": 7}]})),
            step("Seed prerequisites (prepared before this scenario):\n- index: "
                 + json.dumps({"questions": [{"title": "T1", "views": 3}, {"title": "T2"}]}))]}
        self.assertEqual(len(declared_seeds(root)["verified accounts"]), 2)
        catalog = seed_catalog(root)
        self.assertEqual(sorted(catalog["verified accounts"]), ["a", "b"])
        self.assertEqual(catalog["index"]["questions"], [{"title": "T1", "score": 7, "views": 3}, {"title": "T2"}])

    def test_a_requirement_without_seeds_has_an_empty_catalogue(self):
        self.assertEqual(seed_catalog(step("A fresh browser opens the page.")), {})

    def test_required_values_skip_secrets_timestamps_and_prose(self):
        catalog = {"accounts": {"u": {"email": "u@x", "password": "Password123!", "asked": "2026-07-01T12:00:00Z"}},
                   "note": "Each other account has a distinct unused passport assigned by the evaluator; use source data"}
        self.assertEqual(required_values(catalog), ["u@x"])

    def test_missing_values_are_reported_from_stored_text(self):
        dump = {"User": [{"email": "u@x", "name": None}]}
        self.assertEqual(seed_feedback(dump, ["u@x", "Helpful User"]), ["Helpful User"])

    def test_merge_keeps_the_first_of_two_conflicting_scalars(self):
        self.assertEqual(merge({"a": 1}, {"a": 2, "b": 3}), {"a": 1, "b": 3})


class BenchmarkSeedTest(unittest.TestCase):
    """Every Lite task's seed lines parse; the benchmark is the format's only definition."""

    def test_lite_tasks_parse(self):
        import yaml
        root = Path(__file__).resolve().parents[2] / "benchmark/lite"
        if not root.is_dir():
            self.skipTest("benchmark materials are outside this checkout")
        expected = {"keep": 1, "stackoverflow": 3, "prestashop": 3, "ctrip": 6, "12306": 3, "bookstack": 0}
        for task, kinds in expected.items():
            tree = yaml.safe_load((root / f"arc-bench-lite--{task}/requirements.yaml").read_text())
            self.assertEqual(len(seed_catalog(tree)), kinds, task)


if __name__ == "__main__":
    unittest.main()
