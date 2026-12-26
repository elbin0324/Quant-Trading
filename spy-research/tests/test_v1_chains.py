import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from quant.v1_chains import MEMBER, extract

HEADER = "date,contract,expiration,type,strike,open_interest,iv,delta,gamma,volume\n"
CALL = "2026-11-02,SPY261217C00750500,2026-12-17,C,750.5,0,0.1980,0.5,0.01230,7\n"
PUT = "2026-11-02,SPY261102P00750000,2026-11-02,P,750,,,,,\n"


class MariluxTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "sample.zip"
        self.target = Path(tmp.name) / "sample.csv.gz"

    def convert(self, rows, header=HEADER):
        with ZipFile(self.source, "w") as archive:
            archive.writestr(MEMBER, header + rows)
        return extract(self.source, self.target)

    def test_inclusive_window_precision_missing_and_zero(self):
        late = CALL.replace("261217", "261218").replace("12-17", "12-18")
        wrong = CALL.replace("SPY", "SPX")
        stats = self.convert(CALL + PUT + late + wrong + CALL)
        self.assertEqual(stats["outside_dte"], 1)
        self.assertEqual(stats["nonstandard"], 1)
        self.assertEqual(stats["exact_duplicates"], 1)
        self.assertEqual(stats["missing_open_interest"], 1)
        self.assertEqual(stats["zero_open_interest"], 1)
        self.assertEqual(stats["expiry_missing_iv"], 1)
        first = self.target.read_bytes()
        self.assertEqual(
            gzip.decompress(first).decode().splitlines(),
            [
                "date,expiry,right,strike,open_interest,iv,gamma",
                "2026-11-02,2026-12-17,C,750.5,0,0.1980,0.01230",
                "2026-11-02,2026-11-02,P,750,,,",
            ],
        )
        self.convert(CALL + PUT)
        self.assertEqual(self.target.read_bytes(), first)

    def test_oi_timing_audit_uses_consecutive_observations_only(self):
        next_day = CALL.replace("11-02", "11-03").replace(",0,", ",5,").replace(",7\n", ",\n")
        missing = CALL.replace("11-02", "11-04").replace(",0,", ",,")
        stats = self.convert(CALL + next_day + missing + CALL.replace("11-02", "11-05"))
        self.assertEqual(stats["matched"], 1)
        self.assertEqual(stats["changed"], 1)
        self.assertEqual(stats["above_prior_volume"], 0)
        self.assertEqual(stats["above_current_volume"], 1)

    def test_bad_archive_preserves_previous_output(self):
        self.convert(CALL)
        first = self.target.read_bytes()
        for bad in (
            "",
            CALL + CALL.replace(",0,", ",5,"),
            CALL.replace("11-02", "11-03") + CALL,
            CALL.replace("11-02", "10-30"),
            CALL.replace(",C,", ",X,"),
            CALL.rstrip() + ",junk\n",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.convert(bad)
            self.assertEqual(first, self.target.read_bytes())
        with self.assertRaisesRegex(ValueError, "fields"):
            self.convert(CALL, HEADER.replace("open_interest", "volume"))
