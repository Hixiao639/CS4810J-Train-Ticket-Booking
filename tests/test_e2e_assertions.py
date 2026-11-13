"""Reject E2E text expectations that Playwright's substring matching makes unreachable.

Stage 12 freezes a generated suite before a separate agent repairs the application. An
absence claim that a still-visible sibling entry already satisfies leaves the repair agent
no converging edit: it spends every round, the requirement fails, and the failure is
reported as a broken application. These tests pin the guard that catches it while the
suite is still writable, and the near-misses it must accept.
"""

import unittest

from infrastructure.stages.frontend.triggers.testing import text_claims, unsatisfiable_assertions


# The exact shape that exhausted REQ-2.5 in the 2026-11-09 BookStack run: the retained
# control row "Retained Book 5.5.1" must stay visible, so a substring filter for
# "Book 5.5.1" keeps matching it after the target row is deleted.
FAILING_SUITE = '''import { test, expect } from "./support/context.js";

test("confirm delete removes the book from the Books list", async ({ page, database }) => {
  const targetBookName = "Book 5.5.1";
  const controlBookName = "Retained Book 5.5.1";
  await page.goto(`/books/${encodeURIComponent(targetBookName)}`);
  await page.getByTestId("UI-book-action-delete").click();
  await page.getByTestId("UI-delete-book-confirm").click();
  await expect(
    page.getByTestId("UI-books-book-link").filter({ hasText: controlBookName }),
  ).toBeVisible();
  await expect(
    page.getByTestId("UI-books-book-link").filter({ hasText: "Book 5.5.1" }),
  ).toHaveCount(0);
});
'''


class UnsatisfiableAssertions(unittest.TestCase):
    def test_rejects_absence_claim_defeated_by_a_visible_longer_sibling_entry(self):
        problems = unsatisfiable_assertions(FAILING_SUITE)
        self.assertEqual(len(problems), 1)
        self.assertIn("Book 5.5.1", problems[0])
        self.assertIn("Retained Book 5.5.1", problems[0])
        self.assertIn("substring", problems[0])

    def test_distinct_values_leave_the_absence_claim_satisfiable(self):
        """A retained entry that does not contain the removed value cannot collide."""
        suite = FAILING_SUITE.replace('"Retained Book 5.5.1"', '"Archived handbook 5.5.3"')
        self.assertEqual(unsatisfiable_assertions(suite), [])

    def test_anchored_regular_expression_is_accepted(self):
        """A regular expression matches the whole normalized text, not substrings."""
        suite = FAILING_SUITE.replace(
            'filter({ hasText: "Book 5.5.1" })', 'filter({ hasText: /^Book 5\\.5\\.1$/ })')
        self.assertEqual(unsatisfiable_assertions(suite), [])

    def test_exact_text_lookup_is_accepted(self):
        suite = FAILING_SUITE.replace(
            'page.getByTestId("UI-books-book-link").filter({ hasText: "Book 5.5.1" })',
            'page.getByText("Book 5.5.1", { exact: true })')
        self.assertEqual(unsatisfiable_assertions(suite), [])

    def test_removed_entry_absent_without_a_colliding_control_is_accepted(self):
        suite = '''test("delete", async ({ page }) => {
  await page.getByTestId("UI-books-book-link").filter({ hasText: "Book 5.5.1" }).click();
  await expect(page.getByTestId("UI-books-book-link")).toHaveCount(0);
});
'''
        self.assertEqual(unsatisfiable_assertions(suite), [])

    def test_claims_in_different_tests_do_not_collide(self):
        """Each fixture reuses the database, so a control in another test is not a conflict here."""
        suite = '''test("keeps the control", async ({ page }) => {
  await expect(page.getByTestId("UI-books-book-link").filter({ hasText: "Retained Book 5.5.1" })).toBeVisible();
});

test("removes the target", async ({ page }) => {
  await expect(page.getByTestId("UI-books-book-link").filter({ hasText: "Book 5.5.1" })).toHaveCount(0);
});
'''
        self.assertEqual(unsatisfiable_assertions(suite), [])

    def test_count_and_text_assertions_on_present_entries_are_not_absence_claims(self):
        suite = '''test("lists", async ({ page }) => {
  await page.getByTestId("UI-books-book-link").filter({ hasText: "Book 5.5.1" }).toHaveCount(1);
  await expect(page.getByTestId("UI-book-title")).toHaveText("Book 5.5.1");
});
'''
        self.assertEqual(unsatisfiable_assertions(suite), [])

    def test_claims_are_reported_with_subject_text_and_polarity(self):
        claims = text_claims(FAILING_SUITE)
        self.assertIn({"test": 0, "subject": "UI-books-book-link", "text": "Book 5.5.1", "polarity": "absent"}, claims)
        self.assertIn({"test": 0, "subject": "UI-books-book-link", "text": "Retained Book 5.5.1", "polarity": "present"}, claims)

    def test_hidden_absence_assertion_is_recognised(self):
        suite = '''test("cancel", async ({ page }) => {
  await expect(page.getByTestId("UI-books-book-link").filter({ hasText: "Still here" })).toBeVisible();
  await expect(page.getByTestId("UI-books-book-link").filter({ hasText: "here" })).not.toBeVisible();
});
'''
        problems = unsatisfiable_assertions(suite)
        self.assertEqual(len(problems), 1)
        self.assertIn("Still here", problems[0])


if __name__ == "__main__":
    unittest.main()
