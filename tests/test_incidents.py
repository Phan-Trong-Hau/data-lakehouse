from incidents import drill


def test_fast_scenarios_are_diagnosed_and_restored():
    """The full set of 8 takes about 4 minutes: uv run python -m incidents.drill"""
    rows = drill.run(5, [drill.corrupt_file, drill.wrong_merge, drill.served_tampered,
                         drill.duplicate_delivery, drill.missing_day])
    assert all(r["diagnosed"] and r["clean_after"] and r["state_restored"] for r in rows), rows
