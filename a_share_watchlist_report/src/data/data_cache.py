from pathlib import Path

import pandas as pd

from src.schemas import DAILY_BAR_COLUMNS


def _validate_daily_bar_schema(frame: pd.DataFrame) -> None:
    missing = [column for column in DAILY_BAR_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"daily bar cache missing columns: {', '.join(missing)}")


def write_daily_bar_cache(frame: pd.DataFrame, output_path: str | Path) -> pd.DataFrame:
    _validate_daily_bar_schema(frame)
    normalized = repair_daily_bar_amount_units(frame[DAILY_BAR_COLUMNS].copy())
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    normalized.to_parquet(output, index=False)
    return normalized


def read_daily_bar_cache(input_path: str | Path) -> pd.DataFrame:
    frame = pd.read_parquet(input_path)
    _validate_daily_bar_schema(frame)
    return repair_daily_bar_amount_units(frame[DAILY_BAR_COLUMNS].copy())


def repair_daily_bar_amount_units(frame: pd.DataFrame) -> pd.DataFrame:
    """Repair old Tencent rows where amount was cached as trading volume."""
    normalized = frame.copy()
    if normalized.empty or "source" not in normalized.columns:
        return normalized

    source = normalized["source"].astype(str)
    amount = pd.to_numeric(normalized["amount"], errors="coerce")
    close = pd.to_numeric(normalized["close"], errors="coerce")
    needs_repair = source.eq("akshare_tencent") & amount.notna() & close.gt(0) & amount.lt(30_000_000)
    if not needs_repair.any():
        return normalized

    if "volume" in normalized.columns:
        volume = pd.to_numeric(normalized["volume"], errors="coerce")
        normalized.loc[needs_repair & volume.isna(), "volume"] = amount.loc[needs_repair & volume.isna()]
    normalized.loc[needs_repair, "amount"] = amount.loc[needs_repair] * close.loc[needs_repair] * 100
    return normalized
