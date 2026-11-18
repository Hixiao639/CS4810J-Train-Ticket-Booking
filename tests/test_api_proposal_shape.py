import unittest

from infrastructure.stages.backend.primitives import (ApiProposalFormatError, apply_decomposition,
    hoist_requirement_apis)

API = {"read": {}, "write": {}}


class HoistRequirementApisTest(unittest.TestCase):
    def test_list_closed_inside_apis_moves_to_the_top_level(self):
        response = {"apis": {"API-a": API, "requirement_apis": ["API-a"]}}
        self.assertEqual(hoist_requirement_apis(response),
            {"apis": {"API-a": API}, "requirement_apis": ["API-a"]})

    def test_top_level_list_wins_and_the_nested_copy_is_dropped(self):
        response = {"apis": {"API-a": API, "requirement_apis": ["API-x"]}, "requirement_apis": ["API-a"]}
        self.assertEqual(hoist_requirement_apis(response),
            {"apis": {"API-a": API}, "requirement_apis": ["API-a"]})

    def test_an_api_record_named_requirement_apis_is_left_alone(self):
        response = {"apis": {"requirement_apis": API}}
        self.assertIs(hoist_requirement_apis(response), response)

    def test_missing_list_still_fails_with_feedback_naming_the_api_ids(self):
        with self.assertRaises(ApiProposalFormatError) as raised:
            apply_decomposition({"apis": {}, "requirements": {}}, {"apis": {"API-a": API}}, "REQ-1",
                {"requirements": {}})
        self.assertEqual(raised.exception.feedback["received_api_ids"], ["API-a"])
        self.assertIn("sibling", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
