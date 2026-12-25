import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from region_mapping import employee_prefix, enrich_visit_records, load_region_map  # noqa: E402


class RegionMappingTests(unittest.TestCase):
    def test_employee_prefix_uses_leading_letters(self):
        self.assertEqual(employee_prefix("QUNI0101"), "QUNI")
        self.assertEqual(employee_prefix(" hcmc0601 "), "HCMC")
        self.assertIsNone(employee_prefix(""))

    def test_qn_employee_stays_mien_bac_even_for_ka_customer(self):
        rows = [
            {
                "ma_nv": "QUNI0101",
                "ten_nhan_vien": "Vũ Văn Tân",
                "loai_kh": "KA Miền Trung 1",
                "ma_kh": "TEST001",
            }
        ]
        enriched = enrich_visit_records(rows, strict=True)
        self.assertEqual(enriched[0]["vung_code"], "MB")
        self.assertEqual(enriched[0]["vung"], "Miền Bắc")
        self.assertEqual(enriched[0]["vung_source"], "ma_nv_prefix")
        self.assertEqual(enriched[0]["loai_kh"], "KA Miền Trung 1")

    def test_historical_bootstrap_prefixes_map_to_confirmed_regions(self):
        cases = {
            "HNI02": ("MB", "Miền Bắc"),
            "HNC": ("MB", "Miền Bắc"),
            "THA01": ("MB", "Miền Bắc"),
            "THHO0101": ("MB", "Miền Bắc"),
            "MNU": ("MN", "Miền Nam"),
            "MEKO": ("MN", "Miền Nam"),
        }
        for employee_code, expected in cases.items():
            with self.subTest(employee_code=employee_code):
                enriched = enrich_visit_records([{"ma_nv": employee_code}], strict=True)
                self.assertEqual(enriched[0]["vung_code"], expected[0])
                self.assertEqual(enriched[0]["vung"], expected[1])
                self.assertEqual(enriched[0]["vung_source"], "ma_nv_prefix")

    def test_unknown_prefix_fails_only_in_explicit_strict_mode(self):
        with self.assertRaisesRegex(ValueError, "Unmapped employees/prefixes"):
            enrich_visit_records([{"ma_nv": "NEWX0101"}], strict=True)

    def test_unknown_prefix_is_preserved_when_strict_disabled(self):
        enriched = enrich_visit_records([{"ma_nv": "NEWX0101"}], strict=False)
        self.assertEqual(enriched[0]["vung"], "Chưa phân vùng")
        self.assertEqual(enriched[0]["vung_code"], "UNMAPPED")
        self.assertEqual(enriched[0]["vung_source"], "unmapped")

    def test_unmapped_diagnostics_omit_employee_identifiers(self):
        records = [
            {"ma_nv": "SYNTHALPHA9234"},
            {"ma_nv": "SYNTHBETA5678"},
            {"ma_nv": "SYNTHALPHA9234"},
            {"ma_nv": "KNOWN0001"},
        ]
        mapping = {"KNOWN": {"vung_code": "MB", "vung": "Miền Bắc"}}
        with self.assertLogs("mobiwork_sync", level="WARNING") as captured:
            enriched = enrich_visit_records(records, region_map=mapping, strict=False)
        warning = "\n".join(captured.output)
        self.assertIn("Distinct unmapped employee keys: 2", warning)
        self.assertEqual([row["ma_nv"] for row in enriched], [row["ma_nv"] for row in records])
        self.assertEqual([row["vung_code"] for row in enriched], ["UNMAPPED"] * 3 + ["MB"])

        with (
            self.assertLogs("mobiwork_sync", level="WARNING") as strict_logs,
            self.assertRaises(ValueError) as raised,
        ):
            enrich_visit_records(records, region_map=mapping, strict=True)
        error = str(raised.exception)
        self.assertIn("2 distinct employee key(s)", error)
        for diagnostic in (warning, "\n".join(strict_logs.output), error):
            for identifier in (
                "SYNTHALPHA9234", "SYNTHBETA5678", "SYNTHALPHA", "SYNTHBETA", "KNOWN0001",
            ):
                self.assertNotIn(identifier, diagnostic)

    def test_production_default_preserves_unknown_prefix(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("EMPLOYEE_REGION_STRICT", None)
            enriched = enrich_visit_records([{"ma_nv": "NEWX0101"}])
        self.assertEqual(enriched[0]["vung_code"], "UNMAPPED")
        self.assertEqual(enriched[0]["vung"], "Chưa phân vùng")

    def test_master_contains_current_and_bootstrap_historical_prefixes(self):
        mapping = load_region_map()
        expected = {
            "BAGI", "HANC", "HAPH", "HNC", "HNI", "HUYE", "NIBI", "QUNI", "THA", "THHO", "VIPH",
            "BITH", "DALA", "DANO", "KHA", "KHHO", "PHYE",
            "DANA", "QUNA", "QUNG",
            "BDG", "BIDU", "BRVT", "HCM", "HCMC", "MEKO", "MNU", "VTU",
        }
        self.assertTrue(expected.issubset(mapping))


if __name__ == "__main__":
    unittest.main()
