# Investing Terminal

A Bloomberg-Terminal-style trading app for the investing class. It shows a watchlist with live
prices, a chart, orders and a portfolio. Each account starts with **100,000.00 in paper cash**.
The top bar shows CASH, BUYING POWER and EQUITY all the time.

The app uses Python, Tkinter and free Yahoo Finance data. No API key is needed.
`build.bat` packs it into one Windows file.

## Get the app (Windows)

1. Open the [Releases page](../../releases).
2. Download `InvestingTerminal-progress.zip` and unpack it.
3. Double-click `InvestingTerminal.exe`.

SmartScreen can show a blue box, because the file has no signature.
Click **More info**, then **Run anyway**.

## Run from source

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

## Build the exe

Double-click `build.bat`. It makes `dist\InvestingTerminal.exe`.
Test it with `dist\InvestingTerminal.exe --selftest`.

## More

Read [BUILD.md](BUILD.md) for the full list of features, the test results and the limits.
