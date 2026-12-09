# sharadar-mcp

Official [Model Context Protocol](https://modelcontextprotocol.io) server for [Sharadar](https://sharadar.com) data. It lets Claude and other AI assistants look up US company fundamentals, stock and fund prices, corporate actions, insider transactions and institutional holdings: nearly 30 years, point-in-time, with delisted companies included.

It works without a key on the free sample (roughly the Dow Jones 30 tickers). A [subscription](https://sharadar.com/subscribe?utm_source=mcp) unlocks every ticker and deeper history.

## Install

The server runs with [uv](https://docs.astral.sh/uv/), so there is nothing to install first.

### Claude Code

```bash
claude mcp add sharadar -- uvx sharadar-mcp
```

With a subscription, pass your key (shown on your [account page](https://sharadar.com/account)):

```bash
claude mcp add sharadar -e SHARADAR_API_KEY=your-key -- uvx sharadar-mcp
```

### Claude Desktop and other clients

Add this to the client's MCP configuration (`claude_desktop_config.json` for Claude Desktop):

```json
{
  "mcpServers": {
    "sharadar": {
      "command": "uvx",
      "args": ["sharadar-mcp"],
      "env": {
        "SHARADAR_API_KEY": "your-key",
        "SHARADAR_MCP_DIR": "/path/to/a/folder/for/downloads"
      }
    }
  }
}
```

Leave `SHARADAR_API_KEY` out to use the free sample.

## What you can ask

- "What was Apple's quarterly revenue and gross margin over the last three years?"
- "Compare the adjusted close of MSFT and IBM since 2020 and chart it."
- "Which insiders bought Boeing shares this year?"
- "Save ten years of daily prices for the Dow 30 to a CSV and compute rolling volatility."
- "Give me the SQLite schema for the fundamentals table."

## Tools

| Tool | What it does |
|---|---|
| `list_tables` | The tables and what each one holds |
| `describe_table` | The columns of a table, with descriptions and units |
| `query_table` | Query a table by ticker, date and its filter columns. Returns up to 500 rows inline |
| `save_query` | Run a query and write the full result to a local CSV file |
| `bulk_download` | Download a whole table as a zipped CSV (needs a subscription) |
| `get_schema` | `CREATE TABLE` statement for Postgres, SQLite or MySQL |

Small answers come back in the conversation. Larger results are written to a file for the assistant to analyse with code, which is faster and keeps whole tables out of the chat.

## Settings

| Environment variable | Meaning |
|---|---|
| `SHARADAR_API_KEY` | Your API key. Without it the free sample is used |
| `SHARADAR_MCP_DIR` | Folder where `save_query` and `bulk_download` write files. Default: the folder the server starts in. Files are never written outside it |

## Using the data with AI

The data is licensed under the [Sharadar terms](https://sharadar.com/terms). In short: a model running on a machine you control may process the data freely. A hosted AI service may receive limited excerpts, but not a full table, the full history of a security or a bulk file. That is why this server returns small results inline and writes large ones to disk. See [Can I use AI tools with the data?](https://sharadar.com/docs/faqs#can-i-use-ai-tools-with-the-data)

## Related

- [`sharadar`](https://github.com/sharadar-data/sharadar-python): the Python client this server is built on
- [API documentation](https://sharadar.com/docs/intro)

## License

The server code is MIT licensed. Data from the API is licensed under the [Sharadar terms](https://sharadar.com/terms).
