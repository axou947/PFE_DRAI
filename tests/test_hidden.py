import pandas as pd

from pfe_drai.config import load_settings
from pfe_drai.validation.episodes import Episode
from pfe_drai.validation.hidden import hide_mask


def test_hide_mask_covers_onset_target():
    settings = load_settings()
    index = pd.bdate_range("2020-01-01", periods=200)
    ep = Episode(index[100], index[110], "drawdown", -0.12)
    mask = hide_mask(index, ep, settings)
    cfg = settings["models"]["onset"]
    assert mask.iloc[100 - cfg["horizon_days"] - 5]
    assert not mask.iloc[100 - cfg["horizon_days"] - 6]
    assert mask.iloc[100 + cfg["after_start_days"] + cfg["horizon_days"]]
    assert not mask.iloc[100 + cfg["after_start_days"] + cfg["horizon_days"] + 1]
