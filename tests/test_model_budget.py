import os
import unittest
from unittest.mock import patch
from infrastructure.shared.models.budget import ModelBudget, BudgetExceeded


class BudgetTest(unittest.TestCase):
    def test_previous_attempt_counts_toward_stop(self):
        with patch.dict(os.environ, {'MODEL_INITIAL_CALLS':'41','MODEL_INITIAL_TOKENS':'168693','MODEL_MAX_CALLS':'42','MODEL_MAX_TOTAL_TOKENS':'1000000'}):
            budget = ModelBudget()
        budget.before_call()
        with self.assertRaises(BudgetExceeded):
            budget.before_call()

    def test_reported_tokens_stop_next_request(self):
        with patch.dict(os.environ, {'MODEL_INITIAL_CALLS':'0','MODEL_INITIAL_TOKENS':'99','MODEL_MAX_CALLS':'200','MODEL_MAX_TOTAL_TOKENS':'100'}):
            budget = ModelBudget()
        budget.before_call()
        budget.observe({'total_tokens':5})
        with self.assertRaises(BudgetExceeded):
            budget.before_call()

    def test_submission_without_budget_env_still_has_stop_conditions(self):
        with patch.dict(os.environ,{},clear=True):
            budget=ModelBudget()
        self.assertEqual(budget.max_calls,200)
        self.assertEqual(budget.max_tokens,2000000)
