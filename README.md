# Sales BI Dashboard

Upload a sales file (CSV, XLSX or XLS) and get a complete, interactive sales dashboard: KPIs, charts, filters, data
profiling, written insights and downloadable reports. Columns are recognised automatically, so different files work
without any setup.

## Start the app

You need Python 3.12 or newer (https://www.python.org/downloads/). On Windows, tick **Add python.exe to PATH** during setup.

- **Windows:** double-click `start.bat`.
- **macOS or Linux:** open a terminal in this folder and run `bash start.sh`.

The first start needs internet and takes a few minutes to install packages. Later starts are quick and work offline.
The app opens at http://localhost:8501. Go to **Upload Dataset** and drop in a file. Switch between light and dark in
the ⋮ menu at the top right.

When you copy this folder to another device, leave out `.venv`: it only works where it was created. Keep the
`.streamlit` folder, which some systems hide.

## Open it from other devices on your network

The app only accepts connections from the computer it runs on. To let phones or other computers on the same network use
it, start it with `start.bat --server.address 0.0.0.0` (or `bash start.sh --server.address 0.0.0.0`) and open the
Network URL it prints. There is no login, so anyone on that network can then open the app. Do this only on a network
you trust.

## What it does

1. **Reads** the file: detects encoding, delimiter and worksheet, and explains files it cannot use.
2. **Understands** it: converts text dates and numbers (`₹1,23,456.50`, `(250)`, `1.234,56`), then matches columns to
   business fields by name and content. You can correct any match, and the correction is remembered for files with the
   same headers.
3. **Calculates** KPIs, charts and insights for whatever fields exist. Anything missing is explained, never guessed.
4. **Filters** everything at once by date, place, category, product, segment and other suitable columns.
5. **Exports** filtered data, KPIs and insights (CSV, text), charts (PNG) and a PDF report.

The uploaded file is never modified. Each cleaning step works on a copy, is listed with the number of values affected,
and can be turned off. Steps that remove or fill rows are off by default.

## How figures are defined

| Figure | Definition |
|---|---|
| Total orders | Distinct order IDs, so an order with several lines counts once |
| Average order value | Sales ÷ distinct orders |
| Profit margin | Total profit ÷ total sales |
| Average discount | Simple average over records |
| Sales, when there is no sales column | Quantity × unit price, less discount |
| Profit, when there is no profit column | Sales − cost |
| Recent trend | Last three complete months against the three before; a part-filled month is left out |
| Outliers | More than 1.5 × the interquartile range beyond the middle half of values |
| Behaviour segments | Recency, frequency and spend, ranked within the current selection |

## Project structure

```
app.py               Entry point: navigation, active dataset, error boundary
core/                Data logic, no UI code
  loader.py          Reading files, validation
  schema.py          Column types and business-field detection
  prepare.py         Cleaning steps and calculated columns
  analysis.py        Aggregations, trends, discount bands, customer segments
  kpis.py            KPI definitions
  insights.py        Insight rules
  profiling.py       Exploratory analysis and quality checks
  filters.py         Filter logic
  history.py         SQLite upload history
viz/                 Chart definitions, Plotly (screen) and Matplotlib/Seaborn (export) drawing
reports/             CSV, PNG and PDF exports
ui/                  Pages, sidebar, cards, session state
tests/               Automated tests with synthetic files
start.bat, start.sh  Set up on first run, then start the app
```

To add a chart, write one function with `@chart(...)` in `viz/charts.py`. To add an insight, write one function in
`core/insights.py` and list it in `RULES`. To recognise another column name, add it to `ROLES` in `core/schema.py`.

## Tests

After the first start, on Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

The tests open every page with seven differently structured files, including files with missing columns, a non-sales
file and a single row.

## Privacy and limits

- Files are processed in memory on the computer running the app. `data/history.db` keeps only the file name, size, KPI
  summary and column mapping. **Clear history** deletes it.
- The app only accepts connections from this computer (`address` in `.streamlit/config.toml`). It has no login, and its upload history is shared by everyone who can open it. Add access control before hosting it
  for other people.
- The upload limit is 300 MB (`.streamlit/config.toml`).
- Dates such as 03/04/2024 can be ambiguous. The app warns you, and you can set the order under **Cleaning steps**.
- Amounts are assumed to be in one currency.
