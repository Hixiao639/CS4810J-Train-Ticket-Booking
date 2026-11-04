"""Optional process-wide stop thresholds; reported tokens are not currency estimates."""
import os


class BudgetExceeded(RuntimeError):
    pass


class ModelBudget:
    def __init__(self):
        self.calls = int(os.getenv('MODEL_INITIAL_CALLS', '0'))
        self.tokens = int(os.getenv('MODEL_INITIAL_TOKENS', '0'))
        self.max_calls = int(os.getenv('MODEL_MAX_CALLS', '0'))
        self.max_tokens = int(os.getenv('MODEL_MAX_TOTAL_TOKENS', '0'))

    def before_call(self):
        if (self.max_calls and self.calls >= self.max_calls) or (self.max_tokens and self.tokens >= self.max_tokens):
            raise BudgetExceeded(f'Model stop threshold reached: {self.calls} calls, {self.tokens} reported tokens')
        self.calls += 1

    def observe(self, usage):
        self.tokens += int(usage.get('total_tokens') or 0)


_budget = None


def current_budget():
    global _budget
    if _budget is None:
        _budget = ModelBudget()
    return _budget
