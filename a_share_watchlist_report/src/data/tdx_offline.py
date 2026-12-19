"""Automatic downloader and validator for Tongdaxin (TDX) offline daily archives.

Supports conditional updates via HTTP HEAD (Last-Modified / Content-Length),
resumable atomic downloads, safe zip extraction with board/prefix filtering,
and 32-byte .day record parsing. Uses only Python standard library.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import struct
import time
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import zipfile

TDX_BASE_URL = "https://www.tdx.com.cn/products/data/data/vipdoc"
TDX_DBF_BASE_URL = "https://www.tdx.com.cn/products/data/data/dbf"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

DEFAULT_ARCHIVES: dict[str, dict[str, str]] = {
    "sh": {"filename": "shlday.zip", "description": "上海证券市场日线", "kind": "vipdoc"},
    "sz": {"filename": "szlday.zip", "description": "深圳证券市场日线", "kind": "vipdoc"},
    "bj": {"filename": "bjlday.zip", "description": "北京证券市场日线", "kind": "vipdoc"},
    "zs": {"filename": "tdxzs_day.zip", "description": "通达信板块指数日线", "kind": "vipdoc"},
    "gbbq": {"filename": "gbbq.zip", "description": "通达信除权除息、股本变迁与板块配置", "kind": "dbf"},
    "base": {"filename": "base.zip", "description": "通达信行业映射与板块成分包", "kind": "dbf"},
}

DEFAULT_MARKETS: tuple[str, ...] = ("sh", "sz", "zs", "gbbq", "base")

META_EXTRACTION_ALLOWLIST: dict[str, frozenset[str]] = {
    "gbbq": frozenset({"gbbq", "infoharbor_block.dat", "zhb.zip"}),
    "base": frozenset(
        {
            "tdxhy.cfg",
            "tdxhy2.cfg",
            "tdxzsbase.cfg",
            "block_gn.dat",
            "block_fg.dat",
            "block_zs.dat",
        }
    ),
}

# Default stock prefixes for Main Board + ChiNext (excludes 688/689 STAR and BJ).
MAIN_GEM_STOCK_PREFIXES: tuple[str, ...] = (
    "sh600",
    "sh601",
    "sh603",
    "sh605",
    "sz000",
    "sz001",
    "sz002",
    "sz003",
    "sz300",
    "sz301",
)

CORE_INDEX_STEMS: frozenset[str] = frozenset(
    {
        "sh000001",  # 上证指数
        "sh000016",  # 上证50
        "sh000300",  # 沪深300
        "sh000852",  # 中证1000
        "sh000905",  # 中证500
        "sz399001",  # 深证成指
        "sz399006",  # 创业板指
        "sz399300",  # 沪深300(深)
    }
)

FILTER_PROFILES: tuple[str, ...] = ("main_gem", "all")

TDX_DAY_RECORD_STRUCT = struct.Struct("<IIIIIfII")
TDX_DAY_RECORD_SIZE = TDX_DAY_RECORD_STRUCT.size  # 32 bytes


@dataclass(frozen=True)
class RemoteArchiveMeta:
    url: str
    content_length: int | None
    last_modified: str | None
    etag: str | None


@dataclass(frozen=True)
class SyncItemResult:
    market: str
    filename: str
    status: str  # DOWNLOADED, REEXTRACTED, SKIPPED, FAILED
    zip_path: str
    extract_dir: str
    size_bytes: int
    last_modified: str | None
    extracted_day_files: int
    skipped_day_files: int
    sample_latest_date: int | None
    filter_signature: str
    sha256: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class TdxDayBar:
    trade_date: int
    open: float
    high: float
    low: float
    close: float
    amount: float
    volume: int


def parse_tdx_day_bytes(raw: bytes) -> list[TdxDayBar]:
    """Parse raw bytes from a Tongdaxin .day file into daily OHLCV records."""
    if len(raw) % TDX_DAY_RECORD_SIZE != 0:
        raise ValueError(
            f"Invalid .day payload length {len(raw)}: not a multiple of {TDX_DAY_RECORD_SIZE}"
        )
    bars: list[TdxDayBar] = []
    for offset in range(0, len(raw), TDX_DAY_RECORD_SIZE):
        date_int, open_i, high_i, low_i, close_i, amount_f, vol_i, _ = (
            TDX_DAY_RECORD_STRUCT.unpack_from(raw, offset)
        )
        bars.append(
            TdxDayBar(
                trade_date=date_int,
                open=open_i / 100.0,
                high=high_i / 100.0,
                low=low_i / 100.0,
                close=close_i / 100.0,
                amount=float(amount_f),
                volume=int(vol_i),
            )
        )
    return bars


def read_tdx_day_file(day_path: Path) -> list[TdxDayBar]:
    """Read and parse a single Tongdaxin .day file."""
    return parse_tdx_day_bytes(Path(day_path).read_bytes())


def should_include_day_file(
    member_name: str,
    market: str,
    profile: str = "main_gem",
    custom_prefixes: Iterable[str] | None = None,
    include_indices: bool = True,
) -> bool:
    """Decide whether a .day zip member should be extracted for the given filter."""
    path = Path(member_name)
    if path.suffix.lower() != ".day":
        return False
    stem = path.stem.lower()

    if custom_prefixes is not None:
        normalized = tuple(p.lower() for p in custom_prefixes)
        if stem.startswith(normalized):
            return True
        if include_indices and stem in CORE_INDEX_STEMS:
            return True
        return False

    if profile == "all":
        return True

    if profile == "main_gem":
        if market == "zs":
            # tdxzs_day.zip contains Tongdaxin sector/concept index daily files.
            return True
        if stem.startswith(MAIN_GEM_STOCK_PREFIXES):
            return True
        if include_indices and stem in CORE_INDEX_STEMS:
            return True
        return False

    raise ValueError(f"Unknown filter profile '{profile}'. Allowed: {', '.join(FILTER_PROFILES)}")


def _build_filter_signature(
    profile: str,
    custom_prefixes: Iterable[str] | None,
    include_indices: bool,
) -> str:
    if custom_prefixes is not None:
        prefixes_str = ",".join(sorted(p.lower() for p in custom_prefixes))
        return f"custom:{prefixes_str}:indices={int(include_indices)}"
    return f"profile:{profile}:indices={int(include_indices)}"


def inspect_latest_day_date(extract_dir: Path, sample_limit: int = 300) -> int | None:
    """Scan up to sample_limit .day files (prioritizing active benchmarks) for latest trade_date."""
    files = sorted(Path(extract_dir).rglob("*.day"))
    if not files:
        return None
    if len(files) > sample_limit:
        # Evenly stride across the sorted list so we don't only inspect early delisted codes.
        step = max(1, len(files) // sample_limit)
        sampled = files[::step][:sample_limit]
    else:
        sampled = files

    latest: int | None = None
    for day_file in sampled:
        size = day_file.stat().st_size
        if size < TDX_DAY_RECORD_SIZE or size % TDX_DAY_RECORD_SIZE != 0:
            continue
        with day_file.open("rb") as fh:
            fh.seek(-TDX_DAY_RECORD_SIZE, 2)
            last_record = fh.read(TDX_DAY_RECORD_SIZE)
        trade_date = TDX_DAY_RECORD_STRUCT.unpack(last_record)[0]
        if 19900101 <= trade_date <= 21001231:
            if latest is None or trade_date > latest:
                latest = trade_date
    return latest


def fetch_remote_meta(
    url: str,
    timeout: int = 20,
    retries: int = 3,
    retry_backoff: float = 2.0,
) -> RemoteArchiveMeta:
    """Send an HTTP HEAD request with bounded retries to retrieve archive size and Last-Modified."""
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
            with urlopen(req, timeout=timeout) as resp:
                length_hdr = resp.headers.get("Content-Length")
                content_length = int(length_hdr) if length_hdr and length_hdr.isdigit() else None
                return RemoteArchiveMeta(
                    url=url,
                    content_length=content_length,
                    last_modified=resp.headers.get("Last-Modified"),
                    etag=resp.headers.get("ETag"),
                )
        except (HTTPError, URLError, OSError, TimeoutError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(retry_backoff * attempt)
    raise RuntimeError(f"HEAD failed for {url} after {retries} attempts: {last_error}") from last_error


def _compute_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def download_file_atomic(
    url: str,
    dest_path: Path,
    expected_size: int | None = None,
    timeout: int = 60,
    retries: int = 3,
    retry_backoff: float = 2.0,
    chunk_size: int = 256 * 1024,
) -> Path:
    """Download url to dest_path with resume support and atomic rename."""
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_path.with_suffix(dest_path.suffix + ".part")

    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            existing_size = part_path.stat().st_size if part_path.exists() else 0
            if expected_size is not None and existing_size > expected_size:
                part_path.unlink()
                existing_size = 0

            headers = {"User-Agent": USER_AGENT}
            mode = "wb"
            if existing_size > 0:
                headers["Range"] = f"bytes={existing_size}-"
                mode = "ab"

            req = Request(url, headers=headers)
            with urlopen(req, timeout=timeout) as resp:
                status_code = getattr(resp, "status", 200)
                if existing_size > 0 and status_code != 206:
                    mode = "wb"
                    existing_size = 0

                with part_path.open(mode) as fh:
                    while True:
                        chunk = resp.read(chunk_size)
                        if not chunk:
                            break
                        fh.write(chunk)

            actual_size = part_path.stat().st_size
            if expected_size is not None and actual_size != expected_size:
                raise IOError(
                    f"Size mismatch for {url}: expected {expected_size}, got {actual_size}"
                )
            if actual_size == 0:
                raise IOError(f"Downloaded empty file from {url}")

            part_path.replace(dest_path)
            return dest_path
        except (HTTPError, URLError, OSError, TimeoutError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(retry_backoff * attempt)

    raise RuntimeError(f"Failed to download {url} after {retries} attempts: {last_error}") from last_error


def safe_extract_zip(
    zip_path: Path,
    extract_dir: Path,
    market: str = "sh",
    profile: str = "main_gem",
    custom_prefixes: Iterable[str] | None = None,
    include_indices: bool = True,
    clean_first: bool = True,
) -> tuple[int, int]:
    """Safely extract matching .day files and return (extracted_count, skipped_day_count)."""
    zip_path = Path(zip_path)
    extract_dir = Path(extract_dir)
    if clean_first and extract_dir.exists():
        shutil.rmtree(extract_dir)
    extract_dir.mkdir(parents=True, exist_ok=True)
    resolved_root = extract_dir.resolve()

    extracted_count = 0
    skipped_count = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            target = (extract_dir / member.filename).resolve()
            if resolved_root != target and resolved_root not in target.parents:
                raise ValueError(f"Unsafe zip member path detected: {member.filename}")
            if member.is_dir():
                continue
            if Path(member.filename).suffix.lower() != ".day":
                continue
            if not should_include_day_file(
                member.filename,
                market=market,
                profile=profile,
                custom_prefixes=custom_prefixes,
                include_indices=include_indices,
            ):
                skipped_count += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member, "r") as src, target.open("wb") as dst:
                while True:
                    buf = src.read(256 * 1024)
                    if not buf:
                        break
                    dst.write(buf)
            extracted_count += 1
    return extracted_count, skipped_count


def safe_extract_meta_zip(
    zip_path: Path,
    extract_dir: Path,
    allowlist: frozenset[str],
) -> int:
    """Safely extract selected metadata files (gbbq, tdxhy.cfg, block_*.dat, etc.)."""
    zip_path = Path(zip_path)
    extract_dir = Path(extract_dir)
    extract_dir.mkdir(parents=True, exist_ok=True)
    resolved_root = extract_dir.resolve()

    extracted = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            name = Path(member.filename).name
            if name not in allowlist:
                continue
            target = (extract_dir / name).resolve()
            if resolved_root != target and resolved_root not in target.parents:
                raise ValueError(f"Unsafe zip member path detected: {member.filename}")
            with zf.open(member, "r") as src, target.open("wb") as dst:
                while True:
                    buf = src.read(256 * 1024)
                    if not buf:
                        break
                    dst.write(buf)
            extracted += 1
    return extracted


def _load_manifest(manifest_path: Path) -> dict:
    if not manifest_path.exists():
        return {"archives": {}}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("archives"), dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"archives": {}}


def _save_manifest(manifest_path: Path, payload: dict) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(manifest_path)


def sync_tdx_offline_data(
    output_dir: Path,
    markets: Iterable[str] = DEFAULT_MARKETS,
    base_url: str = TDX_BASE_URL,
    extract: bool = True,
    profile: str = "main_gem",
    custom_prefixes: Iterable[str] | None = None,
    include_indices: bool = True,
    force: bool = False,
    timeout: int = 60,
    retries: int = 3,
) -> list[SyncItemResult]:
    """Download and optionally extract Tongdaxin offline daily archives.

    Skips downloading when remote Last-Modified and Content-Length match the local
    manifest and the local archive file exists (unless force=True). If the zip is
    unchanged but the extraction filter profile changed, re-extracts locally.
    """
    output_dir = Path(output_dir)
    zips_dir = output_dir / "zips"
    extracted_root = output_dir / "extracted"
    manifest_path = output_dir / "manifest.json"
    manifest = _load_manifest(manifest_path)
    archives_meta = manifest.setdefault("archives", {})
    filter_sig = _build_filter_signature(profile, custom_prefixes, include_indices)

    results: list[SyncItemResult] = []
    for market in markets:
        if market not in DEFAULT_ARCHIVES:
            raise ValueError(
                f"Unknown market '{market}'. Allowed: {', '.join(DEFAULT_ARCHIVES.keys())}"
            )
        archive_cfg = DEFAULT_ARCHIVES[market]
        filename = archive_cfg["filename"]
        kind = archive_cfg.get("kind", "vipdoc")
        effective_base = base_url if kind == "vipdoc" else TDX_DBF_BASE_URL
        url = f"{effective_base.rstrip('/')}/{filename}"
        zip_path = zips_dir / filename
        extract_dir = extracted_root / ("meta" if kind == "dbf" else market)
        effective_filter_sig = f"dbf:{market}" if kind == "dbf" else filter_sig

        try:
            remote = fetch_remote_meta(url, timeout=min(timeout, 20))
            prev = archives_meta.get(market, {})
            zip_unchanged = (
                not force
                and zip_path.exists()
                and remote.content_length is not None
                and zip_path.stat().st_size == remote.content_length
                and remote.last_modified is not None
                and prev.get("last_modified") == remote.last_modified
            )
            extract_unchanged = (
                not extract
                or (extract_dir.exists() and prev.get("filter_signature") == effective_filter_sig)
            )

            if zip_unchanged and extract_unchanged:
                results.append(
                    SyncItemResult(
                        market=market,
                        filename=filename,
                        status="SKIPPED",
                        zip_path=str(zip_path),
                        extract_dir=str(extract_dir),
                        size_bytes=zip_path.stat().st_size,
                        last_modified=remote.last_modified,
                        extracted_day_files=int(prev.get("extracted_day_files", 0)),
                        skipped_day_files=int(prev.get("skipped_day_files", 0)),
                        sample_latest_date=prev.get("sample_latest_date"),
                        filter_signature=effective_filter_sig,
                        sha256=prev.get("sha256"),
                    )
                )
                continue

            if not zip_unchanged:
                download_file_atomic(
                    url=url,
                    dest_path=zip_path,
                    expected_size=remote.content_length,
                    timeout=timeout,
                    retries=retries,
                )
                sha256 = _compute_sha256(zip_path)
                status = "DOWNLOADED"
            else:
                sha256 = prev.get("sha256") or _compute_sha256(zip_path)
                status = "REEXTRACTED"

            if extract:
                if kind == "dbf":
                    day_files = safe_extract_meta_zip(
                        zip_path,
                        extract_dir,
                        allowlist=META_EXTRACTION_ALLOWLIST.get(market, frozenset()),
                    )
                    skipped_files = 0
                    latest_date = None
                else:
                    day_files, skipped_files = safe_extract_zip(
                        zip_path,
                        extract_dir,
                        market=market,
                        profile=profile,
                        custom_prefixes=custom_prefixes,
                        include_indices=include_indices,
                        clean_first=True,
                    )
                    latest_date = inspect_latest_day_date(extract_dir)
            else:
                day_files, skipped_files, latest_date = 0, 0, None

            item = SyncItemResult(
                market=market,
                filename=filename,
                status=status,
                zip_path=str(zip_path),
                extract_dir=str(extract_dir),
                size_bytes=zip_path.stat().st_size,
                last_modified=remote.last_modified,
                extracted_day_files=day_files,
                skipped_day_files=skipped_files,
                sample_latest_date=latest_date,
                filter_signature=effective_filter_sig,
                sha256=sha256,
            )
            archives_meta[market] = {
                "filename": filename,
                "url": url,
                "size_bytes": item.size_bytes,
                "last_modified": item.last_modified,
                "etag": remote.etag,
                "sha256": sha256,
                "filter_signature": effective_filter_sig,
                "extracted_day_files": day_files,
                "skipped_day_files": skipped_files,
                "sample_latest_date": latest_date,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            results.append(item)
        except Exception as exc:  # noqa: BLE001
            results.append(
                SyncItemResult(
                    market=market,
                    filename=filename,
                    status="FAILED",
                    zip_path=str(zip_path),
                    extract_dir=str(extract_dir),
                    size_bytes=zip_path.stat().st_size if zip_path.exists() else 0,
                    last_modified=None,
                    extracted_day_files=0,
                    skipped_day_files=0,
                    sample_latest_date=None,
                    filter_signature=effective_filter_sig,
                    error=str(exc),
                )
            )

    manifest["last_run_at"] = datetime.now(timezone.utc).isoformat()
    _save_manifest(manifest_path, manifest)
    return results


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download and extract Tongdaxin (TDX) offline daily data archives."
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[2] / "data" / "raw" / "tdx"),
        help="Target directory for zips, extracted .day files, and manifest.json.",
    )
    parser.add_argument(
        "--markets",
        nargs="+",
        default=list(DEFAULT_MARKETS),
        choices=list(DEFAULT_ARCHIVES.keys()),
        help="Markets to sync (default: sh sz zs; excludes bj).",
    )
    parser.add_argument(
        "--profile",
        default="main_gem",
        choices=list(FILTER_PROFILES),
        help="Extraction filter profile: main_gem (600/601/603/605, 000-003, 300/301 + core indices + zs) or all.",
    )
    parser.add_argument(
        "--prefixes",
        nargs="+",
        default=None,
        help="Custom filename prefixes to extract (e.g. sh600 sz000 sz300), overriding --profile.",
    )
    parser.add_argument(
        "--no-indices",
        action="store_true",
        help="Exclude core market indices (e.g. sh000001, sh000300, sz399006) when filtering.",
    )
    parser.add_argument(
        "--no-extract",
        action="store_true",
        help="Only download zip files without extracting .day files.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-download even if remote Last-Modified and size are unchanged.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=60,
        help="Per-request timeout in seconds (default: 60).",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        help="Download retry attempts per archive (default: 3).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON summary.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    results = sync_tdx_offline_data(
        output_dir=Path(args.output_dir),
        markets=args.markets,
        extract=not args.no_extract,
        profile=args.profile,
        custom_prefixes=args.prefixes,
        include_indices=not args.no_indices,
        force=args.force,
        timeout=args.timeout,
        retries=args.retries,
    )
    failed = [r for r in results if r.status == "FAILED"]
    payload = {
        "ok": len(failed) == 0,
        "output_dir": str(Path(args.output_dir).resolve()),
        "results": [asdict(r) for r in results],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for r in results:
            size_mb = r.size_bytes / (1024 * 1024)
            extra = (
                f"error={r.error}"
                if r.error
                else (
                    f"extracted={r.extracted_day_files}, filtered_out={r.skipped_day_files}, "
                    f"latest_date={r.sample_latest_date}"
                )
            )
            print(f"[{r.status}] {r.market} ({r.filename}) {size_mb:.2f} MB | {extra}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
