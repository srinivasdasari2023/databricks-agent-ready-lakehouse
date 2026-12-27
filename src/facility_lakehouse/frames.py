"""Small DataFrame helpers."""

from __future__ import annotations

from pyspark.sql import DataFrame


def without(df: DataFrame, *columns: str) -> DataFrame:
    """Drop columns lazily.

    Inside a declarative pipeline, open-source Spark resolves ``DataFrame.drop`` at once, before the
    upstream table exists. A star expression stays unresolved until the table is there.
    """
    return df.selectExpr(f"* EXCEPT ({', '.join(columns)})")
