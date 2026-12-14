"""A four-month example in integer fen. No ledger is opened."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
import savings


def goal():
    plan = dict(start="2026-11", months=4, initial=20000, budget=25000,
                values={"2026-11": 25000, "2026-12": 15000})
    return savings.build("Demo", 120000, plan)


if __name__ == "__main__":
    g = goal()
    left, months, monthly = savings.need(g, "2026-12")
    print(f"Saved {g['saved']/100:.2f} | Remaining {left/100:.2f} | "
          f"{months} months x {monthly/100:.2f} | End {g['end']}")
