
import unittest

from backend.agents.a4_context import analyze_context


class TestA4Context(unittest.TestCase):
    def test_missing_context_is_reported(self):
        result = analyze_context()

        self.assertEqual(result["status"], "READY")
        self.assertEqual(
            set(result["missing_field_flags"]),
            {"age", "sex", "lesion_location"},
        )
        self.assertEqual(result["risk_indicator"], "UNKNOWN")
        self.assertEqual(result["conflict_flags"], [])

    def test_complete_context_is_recorded(self):
        result = analyze_context(
            age=25,
            sex="male",
            lesion_location="arm",
        )

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["missing_field_flags"], [])
        self.assertEqual(
            {item["field"] for item in result["context_evidence"]},
            {"age", "sex", "lesion_location"},
        )

    def test_invalid_age_is_flagged(self):
        result = analyze_context(age=150)

        self.assertIn("age", result["invalid_field_flags"])
        self.assertEqual(result["risk_indicator"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
