# Zhicai 智财

[简体中文](README.md) · **English** · [Contributing](CONTRIBUTING.md) · [v1.27](CHANGELOG.md)

Zhicai is a personal finance app for Windows that keeps your ledger on your computer. Bring together transactions from WeChat Pay, Alipay, and supported Chinese banks, then use that history to set a savings goal and track your progress. Day-to-day use works offline, with no sign-up or web server required.

**Version 1.27** has a Simplified Chinese interface. This guide includes the Chinese menu labels so you can follow along. The repository provides source code and build instructions. The first build requires an internet connection.

## A savings goal across two years

The [example](examples/goal.py) runs the planning code without opening a ledger. Start with CNY 200 toward a CNY 1,200 goal. Deposit 250 in November and 150 in December 2026. December already has a record, so the remaining 600 is split between January and February 2027. Expect two deposits of 300 and an end date of February 28.

See [test instructions](CONTRIBUTING.md).

## What you can do

- **Explore monthly trends.** In 财务总览, compare assets, recurring income, debt, and investments. Click a month for a breakdown or double-click to open its module. Saving ledger changes records the current month’s loan principal and portfolio totals. Missing historical values stay blank.
- **Reconcile statements.** If a purchase appears in both a payment app and a bank statement, review the suggested match before importing it. Identify transfers between your own accounts and label multiple transactions at once. Bank formats change, so check transaction counts and totals before you confirm an import.
- **Explore income and spending.** Compare monthly or yearly category breakdowns. Select a person or merchant to see money received and paid in one place.
- **Plan for upcoming bills.** Track recurring income, fixed expenses, loan installments, and credit card payments alongside your budget. Record investment holdings, property, and vehicles.
- **Track savings goals.** Compare planned and actual savings on a chart, find the months you fell behind, and see how much to save each month to get back on schedule.

For example, saving **¥200,000 in five years** from a starting balance of zero requires ¥40,000 a year, or about ¥3,333.33 a month, assuming no investment returns. Zhicai can estimate a timeline from your recent income and expenses. You record how much you actually put toward the goal, so a monthly surplus never counts as a deposit automatically.

## Run from source

Use PowerShell on Windows 10 or 11 (x64). The tested setup uses Git, Python 3.12 x64, and Go 1.27.5. Make sure `git`, `python`, and `go` are on your PATH.

```powershell
git clone https://github.com/lancer-1991/zhicai.git
Set-Location zhicai
python -m venv .venv
$env:Path = "$PWD\.venv\Scripts;$env:Path"
python -m pip install -r requirements.txt
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build.ps1 -SelfTest
python .\desktop\desk.py
```

The build script checks out [ezBookkeeping v2.2.0](https://github.com/mayswind/ezbookkeeping/tree/v2.2.0) in `.build/ezbookkeeping`, verifies commit `056a1ea2e72a1586bfa11b4cb0e196c7296587de`, and builds the local importer at `desktop/ezimport.exe`. Go uses the upstream module files in read-only mode.

The `-SelfTest` option runs checks with synthetic data. A successful run writes a report beginning with `OK` to `desktop/test.log`. Tests that require external bank statements or email samples are skipped because those files are excluded from the repository.

On subsequent launches, run this command from the project root.

```powershell
.\.venv\Scripts\python.exe .\desktop\desk.py
```

## Explore the demo ledger

1. In the sidebar, select **体验示例账本** (Try the demo ledger). Changes you make here stay separate from your personal ledger.
2. Open **目标与预测 → 储蓄目标** (Goals and forecasts → Savings goals). Select the five-year example and click **计划与曲线** (Plan and chart).
3. Select a month on the chart and open **差距来源** (Savings shortfalls). Double-click a row to jump to that month and compare the planned amount with the actual deposit.

## Data and backups

When you run from source, Zhicai stores your ledger in `desktop/Data/`. **Your ledger may be stored in plain text.** To move to another computer, export a backup in the app and restore it on the other computer. Separate copies do not sync or merge automatically.

## Contributing

The desktop app uses Python and PySide6. A Go helper runs the ezBookkeeping statement converters locally.

| Area | Files in `desktop/` |
| --- | --- |
| Desktop interface and ledger storage | `desk.py`, `engine.py` |
| Statement imports and reconciliation | `bridge.go`, `bankpdf.py`, `extra_banks.py`, `cardmail.py`, `reconcile.py` |
| Savings, budgets, recurring bills, and investments | `savings.py`, `billbudget.py`, `recurring.py`, `portfolio.py` |

The repository tracks only explicitly allowed files. Update `.gitignore` when adding a module and review `git diff --cached` before committing. Use fictional data for bug reports and tests. Keep real statements, ledgers, passwords, card numbers, contact details, and personal file paths out of commits, issues, and screenshots.

## License and acknowledgments

Zhicai's original code is available under the [MIT License](LICENSE). Zhicai is independently maintained. Thanks to the ezBookkeeping contributors for their statement converters. See [third-party notices](THIRD_PARTY.md) for dependencies and upstream licensing.
