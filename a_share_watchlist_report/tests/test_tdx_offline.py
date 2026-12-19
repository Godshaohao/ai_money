from __future__ import annotations

import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from src.data.tdx_offline import (
    RemoteArchiveMeta,
    TDX_DAY_RECORD_STRUCT,
    parse_tdx_day_bytes,
    safe_extract_zip,
    should_include_day_file,
    sync_tdx_offline_data,
)


def _build_day_bytes(trade_date: int, close_yuan: float = 12.34) -> bytes:
    close_fen = int(round(close_yuan * 100))
    return TDX_DAY_RECORD_STRUCT.pack(
        trade_date,
        close_fen - 10,
        close_fen + 20,
        close_fen - 30,
        close_fen,
        1234567.5,
        100000,
        0,
    )


def _build_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


class TestTdxOffline(unittest.TestCase):
    def test_parse_tdx_day_bytes_valid_and_invalid(self) -> None:
        raw = _build_day_bytes(20261215, 10.50) + _build_day_bytes(20261216, 11.20)
        bars = parse_tdx_day_bytes(raw)
        self.assertEqual(len(bars), 2)
        self.assertEqual(bars[0].trade_date, 20261215)
        self.assertAlmostEqual(bars[0].close, 10.50)
        self.assertEqual(bars[1].trade_date, 20261216)
        self.assertAlmostEqual(bars[1].close, 11.20)

        with self.assertRaises(ValueError):
            parse_tdx_day_bytes(b"short")

    def test_main_gem_filter_rules(self) -> None:
        # Included: Main Board + ChiNext + core indices + zs sector indices
        for name, market in [
            ("sh600519.day", "sh"),
            ("sh601318.day", "sh"),
            ("sh603259.day", "sh"),
            ("sh605001.day", "sh"),
            ("sh000300.day", "sh"),
            ("sz000001.day", "sz"),
            ("sz002594.day", "sz"),
            ("sz300750.day", "sz"),
            ("sz301001.day", "sz"),
            ("sz399006.day", "sz"),
            ("sh880301.day", "zs"),
        ]:
            self.assertTrue(should_include_day_file(name, market=market, profile="main_gem"), name)

        # Excluded: STAR 688/689, BJ, funds, bonds
        for name, market in [
            ("sh688981.day", "sh"),
            ("sh689009.day", "sh"),
            ("sh510300.day", "sh"),
            ("sh113050.day", "sh"),
            ("sz159915.day", "sz"),
            ("bj430047.day", "bj"),
        ]:
            self.assertFalse(should_include_day_file(name, market=market, profile="main_gem"), name)

        # Indices can be excluded via include_indices=False
        self.assertFalse(
            should_include_day_file("sh000300.day", market="sh", profile="main_gem", include_indices=False)
        )

    def test_safe_extract_zip_blocks_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            evil_zip = tmp_path / "evil.zip"
            evil_zip.write_bytes(_build_zip_bytes({"../escape.day": b"0" * 32}))
            with self.assertRaises(ValueError):
                safe_extract_zip(evil_zip, tmp_path / "out", market="sh", profile="all")

    def test_sync_filters_skips_and_reextracts_on_profile_change(self) -> None:
        payload = _build_zip_bytes(
            {
                "sh600519.day": _build_day_bytes(20261216, 1500.00),
                "sh688981.day": _build_day_bytes(20261216, 95.00),
                "sh000300.day": _build_day_bytes(20261216, 4000.00),
            }
        )
        meta = RemoteArchiveMeta(
            url="https://example.test/shlday.zip",
            content_length=len(payload),
            last_modified="Wed, 16 Dec 2026 09:28:02 GMT",
            etag='"sh123"',
        )

        def fake_download(url: str, dest_path: Path, **kwargs) -> Path:
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(payload)
            return dest_path

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "tdx"
            with (
                patch("src.data.tdx_offline.fetch_remote_meta", return_value=meta),
                patch("src.data.tdx_offline.download_file_atomic", side_effect=fake_download) as dl_mock,
            ):
                # 1. First sync with main_gem: keeps 600519 + 000300, filters out 688981
                first = sync_tdx_offline_data(out_dir, markets=["sh"], profile="main_gem")
                self.assertEqual(first[0].status, "DOWNLOADED")
                self.assertEqual(first[0].extracted_day_files, 2)
                self.assertEqual(first[0].skipped_day_files, 1)
                self.assertEqual(first[0].sample_latest_date, 20261216)
                self.assertFalse((out_dir / "extracted" / "sh" / "sh688981.day").exists())
                self.assertEqual(dl_mock.call_count, 1)

                # 2. Same profile again -> SKIPPED without download
                second = sync_tdx_offline_data(out_dir, markets=["sh"], profile="main_gem")
                self.assertEqual(second[0].status, "SKIPPED")
                self.assertEqual(dl_mock.call_count, 1)

                # 3. Switch to include_indices=False -> REEXTRACTED locally without re-downloading
                third = sync_tdx_offline_data(
                    out_dir, markets=["sh"], profile="main_gem", include_indices=False
                )
                self.assertEqual(third[0].status, "REEXTRACTED")
                self.assertEqual(third[0].extracted_day_files, 1)
                self.assertEqual(third[0].skipped_day_files, 2)
                self.assertEqual(dl_mock.call_count, 1)
                self.assertFalse((out_dir / "extracted" / "sh" / "sh000300.day").exists())


if __name__ == "__main__":
    unittest.main()
