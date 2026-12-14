import unittest

from runner import load_config, build_prompt

class ConfigurationTests(unittest.TestCase):

    def test_reproduction_instructions_are_isolated(self):
        control = build_prompt(
            load_config("review-control")
        )

        experimental = build_prompt(
            load_config("review-reproduction")
        )

        self.assertIn(
            "Back every behavioural finding",
            experimental,
        )

        self.assertNotIn(
            "Back every behavioural finding",
            control,
        )

if __name__ == "__main__":
    unittest.main()
