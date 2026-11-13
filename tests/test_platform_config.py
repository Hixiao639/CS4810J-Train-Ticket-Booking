"""Check upload configuration using platform-injected credentials without network calls."""
import os
import unittest
from unittest.mock import patch
from infrastructure.shared.models.text import TextModel
from infrastructure.shared.models.vision import VisualModel


class PlatformConfig(unittest.TestCase):
    def test_injected_connection_works_without_local_env_or_model_variable(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-only', 'OPENAI_BASE_URL': 'https://platform.test/v1'}, clear=True), patch('infrastructure.shared.models.text.load_dotenv'), patch('infrastructure.shared.models.vision.load_dotenv'):
            for cls in (TextModel, VisualModel):
                with self.subTest(client=cls.__name__):
                    model = cls()
                    try:
                        self.assertEqual(model.name, 'deepseek-flash')
                        if cls is TextModel:
                            self.assertEqual(model.reasoning, 'low')
                            # Upstream's ceiling; the platform ships no .env, so this default is what it uses.
                            self.assertEqual(model.max_output_tokens, 32768)
                        self.assertEqual(str(model.client.base_url), 'https://platform.test/v1/')
                    finally:
                        model.client.close()

    def test_implementation_stages_can_override_reasoning(self):
        base = {'OPENAI_API_KEY': 'test-only', 'MODEL_REASONING': 'low'}
        cases = [({}, False, 'low'), ({}, True, 'low'),
            ({'IMPLEMENTATION_REASONING': 'none'}, False, 'low'),
            ({'IMPLEMENTATION_REASONING': 'NONE'}, True, 'none')]
        for extra, implementation, expected in cases:
            with self.subTest(extra=extra, implementation=implementation), \
                    patch.dict(os.environ, {**base, **extra}, clear=True), patch('infrastructure.shared.models.text.load_dotenv'):
                model = TextModel(implementation=implementation)
                model.client.close()
                self.assertEqual(model.reasoning, expected)
        with patch.dict(os.environ, {**base, 'IMPLEMENTATION_REASONING': 'medium'}, clear=True), \
                patch('infrastructure.shared.models.text.load_dotenv'), self.assertRaisesRegex(ValueError, 'IMPLEMENTATION_REASONING'):
            TextModel(implementation=True)
