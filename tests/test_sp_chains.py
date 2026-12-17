import gzip
import json
from collections import Counter
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from zipfile import ZipFile

from quant.sp_chains import _day, extract

C = {
    "symbol": "SPY",
    "date": "2024-01-02",
    "expiration": "2024-02-16",
    "strike": "478.50",
    "type": "call",
    "contractID": "SPY240216C00478500",
    "open_interest": "70",
    "implied_volatility": "0.23500",
    "gamma": "0.01000",
}
P = dict(C, type="put", expiration="2024-01-02", contractID="SPY240102P00478500")


class ChainTests(TestCase):
    def test_id_must_match_standard_spy_contract_and_all_terms(self):
        bad = [
            dict(C, contractID="SPY1240216C00478500"),
            dict(C, symbol="SPX"),
            dict(C, strike="478.05"),
            dict(C, type="put"),
            dict(C, expiration="2024-02-15"),
            dict(C, strike="478.5001"),
        ]
        counts = Counter()
        self.assertEqual(list(_day(bad, C["date"], counts)), [])
        self.assertEqual(counts["nonstandard"], len(bad))

    def test_inclusive_window_keep_zeros_blank_missing_and_invalid(self):
        counts = Counter()
        rows = [
            dict(C, open_interest="0", implied_volatility=None, gamma="-0.1"),
            dict(P, open_interest="N/A", implied_volatility="", gamma="0"),
            dict(C, expiration="2024-02-17", contractID="SPY240217C00478500"),
            dict(P, expiration="2024-01-01", contractID="SPY240101P00478500"),
        ]
        call, put = _day(rows, C["date"], counts)
        self.assertEqual(call[2:], ("C", "478.50", "0", "", ""))
        self.assertEqual(put[2:], ("P", "478.50", "", "", "0"))
        self.assertEqual(counts["outside_dte"], 2)
        self.assertEqual(counts["invalid_open_interest"], 1)
        self.assertEqual(counts["missing_implied_volatility"], 2)
        self.assertEqual(counts["invalid_gamma"], 1)

    def test_reject_conflicts_and_mixed_dates(self):
        with self.assertRaisesRegex(ValueError, "conflicting duplicate"):
            list(_day([C, dict(C, gamma="0.02")], C["date"], Counter()))
        with self.assertRaisesRegex(ValueError, "mixed observation"):
            list(_day([C], "2024-01-03", Counter()))
        with self.assertRaisesRegex(ValueError, "invalid expiry"):
            list(_day([dict(C, expiration="20240216")], C["date"], Counter()))

    def test_quarantine_inverted_greeks_not_letter_case(self):
        call = dict(C, type="CALL", delta="-0.21")
        put = dict(P, type="PUT", delta="-0.21")
        counts = Counter()
        self.assertEqual(list(_day([call, put], C["date"], counts)), [])
        self.assertEqual(counts["inverted_call_deltas"], 2)
        normal = list(_day([dict(call, delta="0.79"), put], C["date"], Counter()))
        self.assertEqual([r[2] for r in normal], ["C", "P"])

    @skipUnless(find_spec("ijson"), "requires research extra")
    def test_both_formats_deduplicate_and_reproduce_gzip(self):
        p25 = dict(P, date="2025-01-02", expiration="2025-01-02", contractID="SPY250102P00478500")
        with TemporaryDirectory() as folder:
            archive = Path(folder) / "v3.zip"
            output = Path(folder) / "chains.csv.gz"
            with ZipFile(archive, "w") as z:
                z.writestr("spy_options_data_24.json", json.dumps([[C, C]]))
                mapping = {"2025-01-01": [], "2025-01-02": [p25]}
                z.writestr("spy_options_data_25.json", json.dumps(mapping))
            stats = extract(archive, output, [2024, 2025])
            first = output.read_bytes()
            self.assertEqual(stats[2024]["exact_duplicates"], 1)
            self.assertEqual(stats[2025]["empty"], 1)
            self.assertEqual(
                gzip.decompress(first).decode().splitlines(),
                [
                    "date,expiry,right,strike,open_interest,iv,gamma",
                    "2024-01-02,2024-02-16,C,478.50,70,0.23500,0.01000",
                    "2025-01-02,2025-01-02,P,478.50,70,0.23500,0.01000",
                ],
            )
            extract(archive, output, [2024, 2025])
            self.assertEqual(output.read_bytes(), first)
