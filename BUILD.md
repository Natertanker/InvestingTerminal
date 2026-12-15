# Investing Terminal: progress build

Desktop app for the investing class. It shows a watchlist with live prices, a chart, and a
portfolio tab. It looks like a Bloomberg Terminal: amber text on a dark background, a ticker
tape, and a command line.

The packed file `dist\InvestingTerminal.exe` runs on a Windows 11 laptop with no Python install.
It gets free data from Yahoo Finance. No API key is needed.

## Run it

Double-click `dist\InvestingTerminal.exe`. The start-up picture shows, then the window opens.
The first start can take longer, because Windows unpacks the file and matplotlib builds a font
cache.

The window is 1180 x 720. It fits a 1366 x 768 laptop screen.

## What works now

- **Watchlist**: add and remove symbols. Each row shows last price, change and percent change.
- **Ticker tape**: the first 8 symbols, in amber, under the top bar. Click a symbol to show it.
- **Live prices**: the app asks Yahoo Finance again every 15 seconds by itself. There is no
  refresh button.
- **Chart**: one symbol, 11 ranges (1D to MAX) and 4 chart types (LINE, MOUNTAIN, CANDLE, BARS).
  The chart reloads by itself every 60 seconds. The chart header shows the same last price as
  the watchlist.
- **Bars row**: AUTO, 1m, 3m, 5m, 15m, 30m and 60m. A minute bar brings its own window,
  because Yahoo limits intraday history: 1m shows today, 3m and 5m show 5 days, 15m, 30m and
  60m show 1 month. Yahoo has no 3-minute data, so the app builds 3-minute bars from three
  1-minute bars. AUTO goes back to the bar size of the chosen range.
- **Crosshair**: move the mouse over the chart to read the date and price of a point.
- **Trend lines**: click two points to draw a line. This works on each symbol.
- **Zoom, pan and home**: the mouse wheel zooms, a drag pans, HOME goes back to the full view.
  The zoom stays when the chart reloads.
- **Paper cash**: each student starts with 100,000.00 in cash. The top bar shows CASH, BUYING
  POWER and EQUITY all the time. The portfolio tab shows the same numbers with the holdings value
  and the open profit. A buy takes cash away and a sell puts cash back. A buy that needs more cash
  than the account holds is refused. A working BUY order keeps its own money aside, so the buying
  power goes down until that order fills or is cancelled. CLEAR SAVED puts the cash back to
  100,000.00.
- **Portfolio tab**: add holdings with shares and buy price. The app shows value, profit and loss,
  and totals. Selling part of a holding keeps the average buy price, and the realised profit shows
  in the totals line.
- **BUY and SELL buttons**: they sit on the chart bar. The ticket already has the symbol of the
  chart, so nobody types a ticker.
- **Order ticket**: pick MARKET, LIMIT, STOP (stop loss) or STOP LIMIT. Type the number of shares.
  LIMIT and STOP boxes turn on when the order type needs them. The ticket shows the last price, the
  buying power and the expected value. The order is checked against the holding for a sell and
  against the cash for a buy.
- **Orders tab**: working orders wait here until the price touches them. A market order fills at
  the next quote. A filled order changes the portfolio by itself. Pick a working order and press
  CANCEL ORDER, or the Delete key, to cancel it.
- **Saved state**: symbols, range, bar size, chart type, trend lines, portfolio, orders, realised
  profit and cash go to `%LOCALAPPDATA%\InvestingTerminal\state.json`. The app loads them at
  the next start.
- **Command line**: type a ticker and press Enter. This is the same place where a Bloomberg
  Terminal takes its commands.

## Build

1. Install Python 3.14 (64-bit) on the build laptop. Keep the `py` launcher on.
2. Double-click `build.bat`, or run it in a terminal.

`build.bat` makes `.venv`, installs the pinned libraries from `requirements.txt`, and packs
`dist\InvestingTerminal.exe` with the start-up picture `splash.png`.
If you change the picture, edit `make_splash.py` and run
`.venv\Scripts\python.exe make_splash.py` before the build.

Use the `.venv` Python for every step. The global Python 3.14 on this laptop has old
matplotlib files and cannot import matplotlib.

## Test

```
dist\InvestingTerminal.exe --selftest
```

Exit code 0 means the packed app reached Yahoo Finance and drew a chart.
The log and the picture are in `%TEMP%\investing_terminal\` (`run.log`, `chart.png`).

## Measured on 14 Dec 2026

- Build laptop: Windows 11, Python 3.14.2, PyInstaller 6.22.3, onefile + windowed + splash.
- Build time: 3 to 8 minutes on this laptop, depending on load.
- Exe size: 60,943,349 bytes (58.1 MiB, shown as about 58 MB in Windows).
- The one-file exe unpacks itself at each start. The picture `splash.png` shows first, and it
  closes when the main window is ready.
- `--selftest` passed on the packed exe: SPY price 705.37, 5 quotes, all 11 ranges, all 4 chart
  types, saved state round trip. The run took 16 seconds with a warm font cache. The first run
  took 84 seconds, because matplotlib built its font cache then.
- `--selftest` also checks the order rules: market, limit, stop and stop limit, in both
  directions, plus the position math for a buy and a sell.
- `--selftest` also checks the cash: a buy of 4 at 100 leaves 600, a sell of 4 at 110 gives 1040,
  a buy over the cash is refused, and a working buy order of 5 at 10 takes 50 off the buying
  power.
- The packed exe was started on 14 Dec 2026 and its window was checked in a picture: the top
  bar showed `CASH 100000.00 · BUYING POWER 100000.00 · EQUITY 100000.00`, and the rest of the
  window looked as before.
- The window was driven with code on 14 Dec 2026. It showed `CASH 100000.00 · BUYING POWER
  100000.00 · EQUITY 100000.00`. A buy of 10 SPY filled at 703.59 and the cash went to
  92964.10, the holdings to 7035.55 and the equity to 99999.65. A buy of 1,000,000 SPY was
  refused with the cash message. The window was not looked at, so the look of the new labels
  still needs a check on screen.
- `--selftest` also downloads 1m, 3m and 5m bars. On 14 Dec 2026 it got 18 one-minute bars,
  526 three-minute bars and 316 five-minute bars.
- The source app was driven with code: 3m bars on the 5D window gave 525 rows with step 3m,
  and 1m bars on the 1D window gave 15 rows. Pictures of both charts were checked.
- The packed exe was started and its window was checked in a picture: the watchlist and the
  chart header both showed 705.37 for SPY.
- Yahoo answered in 0.1 to 1.4 seconds for most chart requests.
- The source app was tested with code-driven events: zoom, home, pan and trend lines.
- Not tested: a downloaded copy on a student laptop. Windows adds a "downloaded" mark to such
  files, so SmartScreen can show a blue "Windows protected your PC" box. No code-signing
  certificate is used, so the user may need "More info" then "Run anyway".

## Not built yet

- Market overview.
- Company info and news.
- Export and import of a file, to move a saved setup between laptops.

## Limits

- Free Yahoo Finance data can be about 15 minutes behind in market hours.
- Yahoo gives 1-minute prices only for the last 7 days and 5-minute prices only for the last
  60 days. The app asks for a window that fits, so it never shows an empty minute chart on a
  normal trading day.
- The exe is large, because matplotlib and pandas travel inside it.
