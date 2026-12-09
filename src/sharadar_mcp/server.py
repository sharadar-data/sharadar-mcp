"""MCP server for the Sharadar data API.

Small results come back inline. Anything larger is written to a local file, so
the assistant works on the file with code instead of reading whole tables into
the conversation.
"""

from __future__ import annotations

import functools
import os
import warnings
from pathlib import Path
from typing import Dict, List, Optional

import sharadar
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import __version__

DEFAULT_ROWS = 100
MAX_INLINE_ROWS = 500
PAGE_SIZE = 10000
SOURCE = "mcp"

TABLES: Dict[str, str] = {
    "fundamentals": "Company financial statements and ratios, as reported and restated (legacy code SF1)",
    "stocks": "End-of-day stock prices: open, high, low, close, volume, adjusted close (SEP)",
    "funds": "End-of-day fund and ETF prices (SFP)",
    "daily": "Daily valuation metrics: market cap, EV, P/E, P/B, P/S, EV/EBITDA",
    "metrics": "Price-based metrics: moving averages, 52-week highs and lows, beta, volume averages",
    "tickers": "Securities master: one row per security and table, with sector, exchange, listing dates",
    "actions": "Corporate actions: splits, dividends, ticker changes, delistings, mergers",
    "events": "Material corporate events from 8-K filings",
    "sp500": "S&P 500 constituents, current and historical additions and removals",
    "insiders": "Insider transactions from Forms 3, 4 and 5 (SF2)",
    "holdings": "Institutional holdings from 13F filings, by investor and security (SF3)",
    "holdings_ticker": "Institutional holdings summarised by security (SF3A)",
    "holdings_investor": "Institutional holdings summarised by investor (SF3B)",
    "descriptions": "Data dictionary: every column of every table",
}

INSTRUCTIONS = f"""\
Sharadar: US public company data (fundamentals, prices, corporate actions, insiders, \
institutional holdings), point-in-time and including delisted companies. Docs: https://sharadar.com/docs/intro

How to use these tools:
- Start with list_tables, then describe_table to see a table's columns before querying it.
- query_table returns up to {MAX_INLINE_ROWS} rows inline. Ask only for the columns and dates you need.
- For more rows use save_query, which writes a CSV file locally. Analyse that file with code instead of \
reading it into the conversation. For a whole table use bulk_download.
- Only the columns describe_table marks as filters can be filtered on. A filter on any other column is ignored by the API.
- Dates are YYYY-MM-DD. Delisted tickers are in the same tables as live ones.
- In fundamentals, pick one `dimension` (for example ARQ for as-reported quarterly, MRY for restated annual).

Access:
- The API key comes from the SHARADAR_API_KEY environment variable. Never ask the user to paste a key into the chat.
- With no key, the free sample is used: roughly the Dow Jones 30 tickers. An "Exceeds free tier" error means the \
request needs a subscription: {sharadar.errors.subscribe_url(SOURCE)}
- The data is licensed (https://sharadar.com/terms). Limited excerpts may be sent to a hosted AI service; \
full tables, the full history of a security and bulk files may not. Keep large results in local files.
"""

server = MCPServer(
    "sharadar",
    title="Sharadar",
    instructions=INSTRUCTIONS,
    website_url="https://sharadar.com",
    version=__version__,
)

_client: Optional[sharadar.Client] = None


def client() -> sharadar.Client:
    global _client
    if _client is None:
        _client = sharadar.Client(source=SOURCE)
    return _client


def output_dir() -> Path:
    """Where files are written: SHARADAR_MCP_DIR, or the directory the server started in."""
    return Path(os.environ.get("SHARADAR_MCP_DIR") or os.getcwd()).expanduser().resolve()


def resolve_output(path: str) -> Path:
    """A path inside the output directory. Refuses anything that would land outside it."""
    base = output_dir()
    target = Path(path).expanduser()
    target = (target if target.is_absolute() else base / target).resolve()
    if target != base and base not in target.parents:
        raise ValueError(
            f"Files can only be written inside {base}. Set SHARADAR_MCP_DIR to change that directory."
        )
    return target


def _query(
    ticker: Optional[str],
    start: Optional[str],
    end: Optional[str],
    fields: Optional[str],
    sort: Optional[str],
    filters: Optional[Dict[str, str]],
) -> Dict[str, object]:
    query: Dict[str, object] = {"start": start, "end": end, "fields": fields, "sort": sort}
    merged = dict(filters or {})
    if ticker:
        merged["ticker"] = ticker
    query["filters"] = merged
    return query


def _with_notes(body: str, notes: List[str]) -> str:
    return body if not notes else body.rstrip("\n") + "\n\n" + "\n".join(f"Note: {n}" for n in notes)


def _key_note() -> List[str]:
    if client().is_sample_key:
        return ["no API key is set, so this is the free sample (roughly the Dow Jones 30 tickers)."]
    return []


def tool(func):
    """Register a tool. API refusals and bad arguments reach the assistant with their message."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except (sharadar.SharadarError, ValueError, OSError) as exc:
            raise ToolError(str(exc)) from exc

    server.tool()(wrapper)
    return wrapper


@tool
def list_tables() -> str:
    """List the Sharadar tables with a one-line description of each."""
    lines = [f"{name}: {text}" for name, text in TABLES.items()]
    return _with_notes("\n".join(lines), _key_note())


@tool
def describe_table(table: str) -> str:
    """Columns of a table: name, title, unit, whether it can be used as a filter, and description.

    Call this before query_table so that `fields` and `filters` use real column names.
    """
    rows = client().describe(table)
    if not rows:
        raise ValueError(f"No columns found for table '{table}'. Tables: {', '.join(TABLES)}")
    lines = ["column | title | unit | filter | description"]
    for row in rows:
        lines.append(
            " | ".join(
                [
                    str(row.get("indicator") or ""),
                    str(row.get("title") or ""),
                    str(row.get("unittype") or ""),
                    "yes" if row.get("isfilter") == "Y" else "no",
                    str(row.get("description") or "").replace("\n", " "),
                ]
            )
        )
    return "\n".join(lines)


@tool
def query_table(
    table: str,
    ticker: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    fields: Optional[str] = None,
    sort: Optional[str] = None,
    filters: Optional[Dict[str, str]] = None,
    limit: int = DEFAULT_ROWS,
    offset: int = 0,
) -> str:
    """Query a table and return the rows as CSV text.

    table: a name from list_tables.
    ticker: one ticker, or several separated by commas ("AAPL,MSFT").
    start, end: date range, YYYY-MM-DD.
    fields: comma-separated column names to return. Ask for only what is needed.
    sort: one column with a direction, for example "date.asc" or "date.desc".
    filters: other column filters, for example {"dimension": "ARQ"}. Add .gte, .gt,
        .lte or .lt to a column name to compare: {"calendardate.gte": "2020-01-01"}.
        Only columns that describe_table marks "filter: yes" can be used. The API
        ignores a filter on any other column, so check before relying on one.
    limit: rows to return, at most 500. Use save_query for more.
    offset: rows to skip, for paging.
    """
    limit = max(1, min(int(limit), MAX_INLINE_ROWS))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        text = client().get_csv(
            table, limit=limit, offset=offset or None, **_query(ticker, start, end, fields, sort, filters)
        )
    rows = max(text.count("\n") - 1, 0)
    notes = [str(w.message) for w in caught if issubclass(w.category, sharadar.SharadarWarning)]
    if rows >= limit:
        notes.append(
            f"returned the first {rows} rows; there may be more. Narrow the query, page with offset, "
            "or use save_query to write the full result to a file."
        )
    elif rows == 0:
        notes.append("no rows matched.")
    return _with_notes(text, notes + _key_note())


@tool
def save_query(
    table: str,
    path: str,
    ticker: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    fields: Optional[str] = None,
    sort: Optional[str] = None,
    filters: Optional[Dict[str, str]] = None,
    max_rows: Optional[int] = None,
) -> str:
    """Run a query and write every matching row to a local CSV file. Returns the path and row count.

    Use this instead of query_table when the result is large, then analyse the file with code.
    Takes the same query arguments as query_table. `path` is relative to the server's output
    directory. For a whole table, bulk_download is faster.
    """
    target = resolve_output(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    query = _query(ticker, start, end, fields, sort, filters)
    total = 0
    offset = 0
    preview: List[str] = []
    notes: List[str] = []
    partial = target.with_name(target.name + ".part")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with open(partial, "w", encoding="utf-8", newline="") as handle:
            while True:
                size = PAGE_SIZE if max_rows is None else min(PAGE_SIZE, max_rows - total)
                if size <= 0:
                    break
                text = client().get_csv(table, limit=size, offset=offset or None, **query)
                lines = text.splitlines()
                header, body = lines[:1], lines[1:]
                if offset == 0:
                    handle.write("\n".join(header) + "\n")
                    preview = header + body[:3]
                if body:
                    handle.write("\n".join(body) + "\n")
                total += len(body)
                offset += len(body)
                if len(body) < size:
                    break
    os.replace(partial, target)
    notes += sorted({str(w.message) for w in caught if issubclass(w.category, sharadar.SharadarWarning)})
    summary = f"Wrote {total} rows to {target}\n\nFirst rows:\n" + "\n".join(preview)
    return _with_notes(summary, notes + _key_note())


@tool
def bulk_download(table: str, years: str = "full", directory: str = ".") -> str:
    """Download a whole table as a zipped CSV file. Returns the path of the file.

    years: "5", "10" or "full". It must be within the history of the subscription.
    directory: where to save it, relative to the server's output directory.
    Needs a paid API key. Read the file with code, for example pandas.read_csv(path).
    """
    target = resolve_output(directory)
    target.mkdir(parents=True, exist_ok=True)
    path = client().bulk(table, years=years, path=target)
    size = os.path.getsize(path)
    return f"Saved {path} ({size / 1e6:.1f} MB)"


@tool
def get_schema(table: str, dialect: str = "postgres") -> str:
    """CREATE TABLE statement for a table, for loading it into a database.

    dialect: "postgres", "sqlite" or "mysql".
    """
    return client().schema(table, format=dialect)


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
