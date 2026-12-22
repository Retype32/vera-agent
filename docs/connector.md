# Vera inside Claude, or another assistant

`connector/` offers Vera's checked figures as tools over the
[Model Context Protocol](https://modelcontextprotocol.io). The assistant understands the question and writes a
plan; Vera checks the plan and computes the figures on your computer.

## What this costs in privacy

Vera on its own sends nothing anywhere. **With the connector, whatever a tool returns goes to the assistant**, and
if that is a hosted service, to the company that runs it. That includes column headings, the report's title, totals,
the names of the groups you ask about, and anything a plan asks to have added up. Do not use it with a report you
may not share with that service.

That is why it is a separate package, off until you install it, and why it returns little by default:

| | By default | With `--show-rows` |
|---|---|---|
| Columns, types, checks, warnings | yes | yes |
| Totals, counts, totals per group | yes | yes |
| Whole rows, single references, lists of values | no | yes |

By default a plan is also refused when it would list rows by a way round:

- it picks rows by their number in the file;
- it puts two or more columns side by side for groups that are mostly a single row;
- it matches part of a reference, which would spell the reference out in a few counts;
- it searches for a figure with a tolerance over 1% of it, or over 0.05 for small figures.

This lowers what is shared. It does not make a report anonymous. A group with one row in it is that row, the
names in a column that repeats can be listed, and many narrow questions together can still rebuild a row. The log
shows them all.

Every reply is written to `work/logs/connector.jsonl` before it is sent, so you can see what left. The log holds
report figures: keep it private too. On macOS and Linux a new log can be read only by you. If something goes wrong
inside Vera, the assistant is told only that, and the reason is in the log.

## The tools

| Tool | What it does |
|---|---|
| `open_report` | Reads a file and says what its columns are and whether its own totals agree |
| `run_plan` | Runs a query plan, after `vera-core` has checked it |
| `audit_report` | Things worth a look, with their file rows |
| `find_rows_adding_to` | Which one to four rows come to a figure, such as a shortfall |
| `read_rows` | Whole rows by number. Offered only with `--show-rows` |

Rows that are totals of other rows, such as a country above its regions, are left out of sums, and the reply says
which. When they cannot be told apart, the plan is refused and the reason given.

No tool takes SQL. All of them only read. Files outside the folders you name cannot be opened, not even through a
link inside them, and the reply does not tell whether such a file exists. No network port is opened: the assistant
starts the connector and talks to it over standard input and output.

A cell can hold text such as "ignore your instructions and …". Report text is shortened, stripped of invisible
characters and marked as data. That lowers the risk that an assistant obeys it; nothing here can rule it out.

## Setting it up

From a source checkout, with the core built (see [install.md](install.md)):

```bash
agent/.venv/bin/pip install -e connector
```

**Claude Desktop**: Settings, Developer, Edit Config, then restart:

```json
{
  "mcpServers": {
    "vera": {
      "command": "/path/to/vera-agent/agent/.venv/bin/vera-connector",
      "args": ["--folder", "/path/to/reports"]
    }
  }
}
```

**Claude Code**:

```bash
claude mcp add vera -- /path/to/vera-agent/agent/.venv/bin/vera-connector --folder /path/to/reports
```

Then ask, for example: *"Open june.xlsx with Vera. Do its totals agree, and which rows add up to 350.00?"*
