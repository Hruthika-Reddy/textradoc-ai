"""Safe computation over extracted tables.

The LLM never writes code. It fills in a small, validated :class:`TableQuery`
(filters, grouping, one aggregate, sorting, a row limit) and this module executes
it with pandas. Column names are matched against the real table, values are
compared as data, and nothing is evaluated, so a malicious document or question
cannot run code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field, field_validator

if TYPE_CHECKING:
    import pandas as pd

MAX_RESULT_ROWS = 50

FilterOp = Literal["==", "!=", ">", ">=", "<", "<=", "contains"]
AggregateOp = Literal["sum", "mean", "median", "min", "max", "count"]

_NUMBER = re.compile(r"^\(?[-+]?[$€£₹¥]?\s*[-+]?\d[\d,]*(\.\d+)?\s*%?\)?$")
_MD_SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")


class TableError(ValueError):
    """The query does not fit the table (unknown column, wrong type, ...)."""


@dataclass(slots=True)
class TableData:
    """A table as a header plus string cells."""

    caption: str | None
    header: list[str]
    rows: list[list[str]]


def parse_markdown_table(text: str) -> TableData | None:
    """Recover cells from a GitHub-style Markdown table (with an optional caption)."""
    lines = [line.strip() for line in text.strip().splitlines()]
    start = next((i for i, line in enumerate(lines) if line.startswith("|")), None)
    if start is None or start + 1 >= len(lines) or not _MD_SEPARATOR.match(lines[start + 1]):
        return None
    caption = " ".join(line for line in lines[:start] if line) or None

    def cells(line: str) -> list[str]:
        inner = line.strip().strip("|")
        return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", inner)]

    header = cells(lines[start])
    rows = [cells(line) for line in lines[start + 2 :] if line.startswith("|")]
    return TableData(caption, header, rows)


def table_from_chunk(content: str, meta: dict[str, Any]) -> TableData | None:
    """Cells from the chunk's stored JSON, falling back to its Markdown text."""
    stored = meta.get("table") if isinstance(meta, dict) else None
    if isinstance(stored, dict) and isinstance(stored.get("rows"), list) and stored["rows"]:
        rows = [[str(c) if c is not None else "" for c in row] for row in stored["rows"]]
        return TableData(stored.get("caption"), rows[0], rows[1:])
    return parse_markdown_table(content)


def to_number(value: object) -> float | None:
    """Parse "1,234.5", "$12", "15%", "(300)" (negative); None if not numeric."""
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip()
    if not text or not _NUMBER.match(text):
        return None
    negative = text.startswith("(") and text.endswith(")")
    cleaned = re.sub(r"[^\d.\-+]", "", text)
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return -abs(number) if negative else number


def _unique_headers(header: list[str], width: int) -> list[str]:
    names: list[str] = []
    for i in range(width):
        base = (header[i] if i < len(header) else "").strip() or f"column_{i + 1}"
        name, n = base, 2
        while name in names:
            name, n = f"{base}_{n}", n + 1
        names.append(name)
    return names


def to_frame(table: TableData) -> pd.DataFrame:
    """DataFrame with numeric columns converted (a column is numeric if >= 80% parse)."""
    import pandas as pd

    width = max([len(table.header), *(len(r) for r in table.rows)], default=0)
    columns = _unique_headers(table.header, width)
    padded = [row + [""] * (width - len(row)) for row in table.rows]
    frame = pd.DataFrame(padded, columns=columns, dtype="object")
    for column in columns:
        values = [v for v in frame[column] if str(v).strip()]
        parsed = [to_number(v) for v in values]
        if values and sum(p is not None for p in parsed) / len(values) >= 0.8:
            frame[column] = [to_number(v) for v in frame[column]]
    return frame


class TableFilter(BaseModel):
    """One row filter."""

    column: str
    op: FilterOp = "=="
    value: str | float | int | bool


class TableAggregate(BaseModel):
    """One aggregate; ``column`` may be omitted for ``count``."""

    op: AggregateOp
    column: str | None = None


class TableSort(BaseModel):
    """Sort order for the result."""

    column: str
    descending: bool = False


class TableQuery(BaseModel):
    """What the LLM may ask for. Anything else is rejected by validation."""

    table: int = Field(ge=1)
    filters: list[TableFilter] = Field(default_factory=list, max_length=10)
    group_by: list[str] = Field(default_factory=list, max_length=2)
    aggregate: TableAggregate | None = None
    select: list[str] = Field(default_factory=list, max_length=20)
    sort: TableSort | None = None
    limit: int = Field(default=MAX_RESULT_ROWS, ge=1, le=MAX_RESULT_ROWS)

    @field_validator("group_by", "select")
    @classmethod
    def _no_blank(cls, value: list[str]) -> list[str]:
        return [v for v in value if v.strip()]


def _column(frame: pd.DataFrame, name: str) -> str:
    """Resolve a column name case/space-insensitively."""
    if name in frame.columns:
        return name
    wanted = re.sub(r"\s+", " ", name).strip().lower()
    for column in frame.columns:
        if re.sub(r"\s+", " ", str(column)).strip().lower() == wanted:
            return str(column)
    raise TableError(f"Unknown column {name!r}. Columns: {', '.join(map(str, frame.columns))}")


def _is_numeric(frame: pd.DataFrame, column: str) -> bool:
    import pandas as pd

    return bool(pd.api.types.is_numeric_dtype(frame[column]))


def _mask(frame: pd.DataFrame, flt: TableFilter) -> pd.Series:
    column = _column(frame, flt.column)
    series = frame[column]
    if flt.op == "contains":
        return series.astype(str).str.contains(str(flt.value), case=False, regex=False)
    if _is_numeric(frame, column):
        number = to_number(flt.value)
        if number is None:
            raise TableError(f"Column {column!r} is numeric; {flt.value!r} is not a number.")
        target: object = number
    else:
        series = series.astype(str).str.strip().str.lower()
        target = str(flt.value).strip().lower()
        if flt.op not in ("==", "!="):
            raise TableError(f"Column {column!r} is text; use ==, != or contains.")
    ops = {
        "==": series == target,
        "!=": series != target,
        ">": series > target,
        ">=": series >= target,
        "<": series < target,
        "<=": series <= target,
    }
    return ops[flt.op]


def execute(frame: pd.DataFrame, query: TableQuery) -> pd.DataFrame:
    """Run a validated query. Raises :class:`TableError` if it does not fit the table."""
    import pandas as pd

    result = frame
    for flt in query.filters:
        result = result[_mask(result, flt)]

    groups = [_column(result, g) for g in query.group_by]
    if query.aggregate is not None:
        agg = query.aggregate
        if agg.op == "count" and agg.column is None:
            if groups:
                result = result.groupby(groups, dropna=False).size().reset_index(name="count")
            else:
                result = pd.DataFrame({"count": [len(result)]})
        else:
            if agg.column is None:
                raise TableError(f"{agg.op} needs a column.")
            column = _column(result, agg.column)
            if agg.op != "count" and not _is_numeric(result, column):
                raise TableError(f"Column {column!r} is not numeric; cannot compute {agg.op}.")
            label = f"{agg.op}_{column}"
            if groups:
                result = (
                    result.groupby(groups, dropna=False)[column].agg(agg.op).reset_index(name=label)
                )
            else:
                result = pd.DataFrame({label: [result[column].agg(agg.op)]})
    elif query.select:
        result = result[[_column(result, c) for c in query.select]]

    if query.sort is not None:
        result = result.sort_values(
            _column(result, query.sort.column), ascending=not query.sort.descending
        )
    return result.head(query.limit).reset_index(drop=True)


def frame_to_markdown(frame: pd.DataFrame) -> str:
    """Small Markdown rendering (no tabulate dependency)."""

    def fmt(value: object) -> str:
        if isinstance(value, float):
            return f"{value:,.4f}".rstrip("0").rstrip(".") if value == value else ""  # NaN check
        return str(value).replace("|", "\\|")

    header = "| " + " | ".join(map(str, frame.columns)) + " |"
    divider = "| " + " | ".join("---" for _ in frame.columns) + " |"
    body = ["| " + " | ".join(fmt(v) for v in row) + " |" for row in frame.itertuples(index=False)]
    return "\n".join([header, divider, *body])


def describe(table: TableData, frame: pd.DataFrame, sample_rows: int = 5) -> str:
    """Schema + a few rows, shown to the planner LLM."""
    kinds = ", ".join(
        f"{c} ({'number' if _is_numeric(frame, str(c)) else 'text'})" for c in frame.columns
    )
    caption = f"Caption: {table.caption}\n" if table.caption else ""
    sample = frame_to_markdown(frame.head(sample_rows))
    return f"{caption}Columns: {kinds}\nRows: {len(frame)}\n{sample}"
