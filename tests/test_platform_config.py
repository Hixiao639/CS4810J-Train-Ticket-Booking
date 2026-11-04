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
                        self.assertEqual(model.name, 'deepseek-v4-flash')
                        if cls is TextModel:
                            self.assertEqual(model.reasoning, 'none')
                            self.assertEqual(model.max_output_tokens, 8192)
                        self.assertEqual(str(model.client.base_url), 'https://platform.test/v1/')
                    finally:
                        model.client.close()
