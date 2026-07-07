from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Iterable

import pandas as pd


NULL_TEXT_VALUES = {"", "-", "--", "null", "None", "nan", "NaN"}


def to_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    text_value = str(value).strip()
    if text_value in NULL_TEXT_VALUES:
        return None
    text_value = text_value.replace(",", "")
    try:
        return Decimal(text_value)
    except InvalidOperation:
        return None


def normalize_money_columns(df: pd.DataFrame, columns: Iterable[str]) -> pd.DataFrame:
    normalized = df.copy()
    for column in columns:
        if column in normalized.columns:
            normalized[column] = normalized[column].map(to_decimal)
    return normalized


def normalize_column_names(df: pd.DataFrame) -> pd.DataFrame:
    normalized = df.copy()
    normalized.columns = [
        str(col).strip().lower().replace(" ", "_").replace("-", "_").replace("/", "_")
        for col in normalized.columns
    ]
    return normalized
