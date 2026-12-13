import unittest

try:
    from .manifest_guard import validate_complete_reports
except ImportError:
    from manifest_guard import validate_complete_reports


class ManifestGuardTests(unittest.TestCase):
    def test_refuses_to_seal_until_every_stage_has_complete_readback(self):
        reports = {
            "prepare": {"status": "prepared"},
            "atlas": {"status": "rendered"},
            "build": {"status": "built"},
            "reopen": {"status": "reopened_and_verified"},
        }
        with self.assertRaisesRegex(ValueError, "hd"):
            validate_complete_reports(reports)
        reports["hd"] = {"status": "partial"}
        with self.assertRaisesRegex(ValueError, "hd"):
            validate_complete_reports(reports)

    def test_accepts_only_all_required_terminal_reports(self):
        reports = {
            "prepare": {"status": "prepared"},
            "atlas": {"status": "rendered"},
            "build": {"status": "built"},
            "reopen": {"status": "reopened_and_verified"},
            "hd": {"status": "rendered"},
        }
        self.assertEqual(validate_complete_reports(reports), tuple(reports))


if __name__ == "__main__":
    unittest.main()
