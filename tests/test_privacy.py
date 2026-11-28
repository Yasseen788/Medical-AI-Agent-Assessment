import unittest
from privacy_checks import contains_identifier

class PrivacyTests(unittest.TestCase):
    def test_email(self):
        self.assertTrue(contains_identifier("demo@example.com"))
    def test_phone(self):
        self.assertTrue(contains_identifier("514-555-0100"))
    def test_general_text(self):
        self.assertFalse(contains_identifier("What is asthma?"))

if __name__ == "__main__":
    unittest.main()
