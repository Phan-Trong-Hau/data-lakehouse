"""Splink model: same normalised fields as the hand-written lab, trained without labels."""

import logging

import pandas as pd
import splink.comparison_library as cl
from splink import DuckDBAPI, Linker, SettingsCreator, block_on

from labs.linkage.fs import normalise

BLOCKING = [block_on("email"), block_on("phone"), block_on("dob"), block_on("name"),
            block_on("substr(name,1,4)", "substr(dob,1,4)")]


def predict(records: list[dict], seed: int = 1) -> list[tuple[tuple, tuple, float]]:
    """[((system, ref), (system, ref), match probability)] for cross-system pairs."""
    logging.getLogger("splink").setLevel(logging.ERROR)
    df = pd.DataFrame([normalise(r) for r in records])
    df["unique_id"] = df["system"] + "|" + df["ref"]
    df["source_dataset"] = df["system"]
    df = df.sort_values("unique_id").reset_index(drop=True)
    df = df[["unique_id", "source_dataset", "name", "dob", "phone", "email"]]
    settings = SettingsCreator(
        link_type="link_only", unique_id_column_name="unique_id",
        comparisons=[cl.JaroWinklerAtThresholds("name", [0.95, 0.88]),
                     cl.DamerauLevenshteinAtThresholds("dob", [1, 2]),
                     cl.ExactMatch("phone"), cl.ExactMatch("email")],
        blocking_rules_to_generate_predictions=BLOCKING,
        retain_intermediate_calculation_columns=False)
    api = DuckDBAPI()
    frames = [api.register(g.reset_index(drop=True), dataset_display_name=name)
              for name, g in df.groupby("source_dataset")]
    linker = Linker(frames, settings)
    linker.training.estimate_probability_two_random_records_match(
        [block_on("email"), block_on("name", "dob")], recall=0.8)
    linker.training.estimate_u_using_random_sampling(max_pairs=1e6, seed=seed)
    linker.training.estimate_parameters_using_expectation_maximisation(block_on("dob"))
    linker.training.estimate_parameters_using_expectation_maximisation(block_on("name"))
    p = linker.inference.predict(threshold_match_probability=0.001).as_pandas_dataframe()
    return [(tuple(a.split("|")), tuple(b.split("|")), float(w)) for a, b, w in
            zip(p["unique_id_l"], p["unique_id_r"], p["match_probability"])]
