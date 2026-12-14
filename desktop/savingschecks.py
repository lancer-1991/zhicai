import engine as e
import savings as sp


def verify():
    p = dict(initial=0, start="2027-01", months=60, budget=400000, values={})
    g = sp.build("五年", 20000000, p)
    rows = sp.timeline(g, now="2026-12")
    assert g["end"] == "2031-12-31" and sp.need(g, "2026-12") == (20000000, 60, 333334)
    assert [r["target"] for r in sp.years(rows)] == [4000000 * i for i in range(1, 6)]
    assert [r["plan"] for r in rows] == [333334, 333333, 333333] * 20
    assert sp.timeline(g, now="2027-03")[2]["gap"] is None
    assert len(sp.csv_data(g, rows, "测试")[1]) == 65
    for amount in sp.TIERS:
        for n in (1, 7, 12, 15, 60, 600):
            other = sp.build("其他", amount * 1000000, dict(p, months=n, initial=81))
            a = sp.timeline(other)
            assert sum(r["plan"] for r in a) == other["target"] - 81
            assert a[-1]["target"] == other["target"]
    h = sp.build(
        "实绩", 20000000, dict(p, values={"2027-01": 200000, "2027-02": 500000, "2027-03": 0, "2027-05": -50000})
    )
    actual = sp.timeline(h, now="2027-05")
    assert [r["gap"] for r in actual[:5]] == [-133334, 33333, -300000, None, -1016667]
    assert actual[4]["missing"] == 1 and actual[5]["total"] == None
    assert sp.need(h, "2027-05") == (19350000, 55, 351819)
    assert sp.need(h, "2032-01") == (19350000, 0, 19350000)
    assert sp.end(dict(start="2027-12", months=3)) == "2028-02-29"
    assert sp.need(sp.build("完成", 100, dict(p, initial=100)), "2027-02")[2] == 0
    d = e.blank()
    assert sp.recommend(d) == None
    h["id"] = e.uid()
    d["goals"].append(h)
    assert e.decode(e.encode(d))["goals"] == [h]
    for wrong in ({"2026-12": 10}, {"2027-01": -1}, {"2032-01": 0}):
        try:
            sp.build("无效", 20000000, dict(p, values=wrong))
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid savings history accepted")
    return " | savings planner, milestones and progress curves"
