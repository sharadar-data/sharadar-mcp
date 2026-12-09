import warnings

import pytest
import sharadar
from mcp.server.mcpserver.exceptions import ToolError

from sharadar_mcp import server


class FakeClient:
    is_sample_key = False

    def __init__(self, pages=None, warn=None):
        self.pages = list(pages or [])
        self.calls = []
        self.warn = warn

    def get_csv(self, table, **query):
        self.calls.append((table, query))
        if self.warn:
            warnings.warn(self.warn, sharadar.SharadarWarning)
        return self.pages.pop(0)

    def describe(self, table):
        return [
            {"indicator": "date", "title": "Price Date", "unittype": "date", "isfilter": "Y", "description": "Trade date."},
            {"indicator": "close", "title": "Close", "unittype": "USD", "isfilter": "N", "description": "Closing\nprice."},
        ]

    def schema(self, table, format="postgres"):
        return f"CREATE TABLE {table} -- {format}"


def csv(n, start=0):
    return "ticker,i\n" + "".join(f"AAPL,{start + i}\n" for i in range(n))


@pytest.fixture
def fake(monkeypatch, tmp_path):
    def install(**kwargs):
        client = FakeClient(**kwargs)
        monkeypatch.setattr(server, "_client", client)
        return client

    monkeypatch.setenv("SHARADAR_MCP_DIR", str(tmp_path))
    return install


def test_list_tables_names_every_table(fake):
    fake()
    text = server.list_tables()
    assert set(sharadar.TABLES) == set(server.TABLES)
    assert all(f"{name}:" in text for name in sharadar.TABLES)
    assert "free sample" not in text


def test_sample_key_is_called_out(fake):
    fake().is_sample_key = True
    assert "free sample" in server.list_tables()


def test_describe_table_is_one_line_per_column(fake):
    fake()
    lines = server.describe_table("stocks").splitlines()
    assert lines[1] == "date | Price Date | date | yes | Trade date."
    assert lines[2] == "close | Close | USD | no | Closing price."


def test_query_table_passes_filters_and_caps_the_limit(fake):
    client = fake(pages=[csv(3)])
    text = server.query_table(
        "fundamentals", ticker="AAPL,MSFT", start="2024-01-01", fields="ticker,i",
        filters={"dimension": "ARQ", "calendardate.gte": "2020-01-01"}, limit=99999,
    )
    table, query = client.calls[0]
    assert table == "fundamentals"
    assert query["limit"] == server.MAX_INLINE_ROWS
    assert query["start"] == "2024-01-01" and query["fields"] == "ticker,i"
    assert query["filters"] == {"dimension": "ARQ", "calendardate.gte": "2020-01-01", "ticker": "AAPL,MSFT"}
    assert text.startswith("ticker,i\nAAPL,0\n")
    assert "Note:" not in text


def test_query_table_says_when_the_result_was_cut_off(fake):
    fake(pages=[csv(5)])
    assert "save_query" in server.query_table("stocks", ticker="AAPL", limit=5)


def test_query_table_reports_no_rows_and_api_notices(fake):
    fake(pages=["ticker,i\n"], warn="The API narrowed the date range")
    text = server.query_table("stocks")
    assert "Note: The API narrowed the date range" in text
    assert "Note: no rows matched." in text


def test_save_query_writes_all_pages_with_one_header(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "PAGE_SIZE", 3)
    client = fake(pages=[csv(3), csv(3, 3), csv(1, 6)])
    text = server.save_query("stocks", "out/prices.csv", ticker="AAPL")
    written = (tmp_path / "out" / "prices.csv").read_text().splitlines()
    assert written == ["ticker,i"] + [f"AAPL,{i}" for i in range(7)]
    assert [q.get("offset") for _, q in client.calls] == [None, 3, 6]
    assert "Wrote 7 rows" in text and "AAPL,0" in text
    assert not list(tmp_path.rglob("*.part"))


def test_save_query_honours_max_rows(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "PAGE_SIZE", 3)
    client = fake(pages=[csv(3), csv(1, 3)])
    server.save_query("stocks", "p.csv", max_rows=4)
    assert [q["limit"] for _, q in client.calls] == [3, 1]
    assert len((tmp_path / "p.csv").read_text().splitlines()) == 5


@pytest.mark.parametrize("bad", ["../escape.csv", "/etc/passwd.csv", "a/../../b.csv"])
def test_files_cannot_be_written_outside_the_output_directory(fake, bad):
    fake(pages=[csv(1)])
    with pytest.raises(ToolError, match="only be written inside"):
        server.save_query("stocks", bad)


def test_get_schema(fake):
    fake()
    assert server.get_schema("stocks", "sqlite") == "CREATE TABLE stocks -- sqlite"


def test_api_refusals_keep_their_message(fake):
    client = fake()

    def refuse(table, **query):
        raise sharadar.FreeTierError("Exceeds free tier. Plans: https://sharadar.com/subscribe?utm_source=mcp", 403)

    client.get_csv = refuse
    with pytest.raises(ToolError, match="utm_source=mcp"):
        server.query_table("stocks", ticker="MRNA")
