# SPDX-FileCopyrightText: Aresys S.r.l. <info@aresys.it>
# SPDX-License-Identifier: MIT

"""SCT SARCalNet CLI unit tests."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
from rich.console import Console
from typer.testing import CliRunner

from sct.cli import sarcalnet as sarcalnet_cli

cli_runner = CliRunner()


class FakeClient:
    """Minimal GeoDB client stub returning canned collection data."""

    def __init__(self, responses: dict[str, pd.DataFrame] | None = None) -> None:
        self.responses = responses or {}
        self.calls: list[tuple[str, dict]] = []

    def get_collection(self, collection: str, **kwargs) -> pd.DataFrame:
        self.calls.append((collection, kwargs))
        return self.responses.get(collection, pd.DataFrame()).copy()


def _sites_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "short_site_id": ["AUSB"],
            "site_name": ["Aus B"],
            "country": ["Australia"],
        }
    )


def _survey_frames() -> dict[str, pd.DataFrame]:
    return {
        "calibration_sites": _sites_frame(),
        "calibration_targets": pd.DataFrame({"target_id": ["PT1"]}),
        "calibration_surveys": pd.DataFrame(
            {
                "target_id": ["PT1"],
                "survey_date": pd.to_datetime(["2024-05-01"]),
                "lat": [-30.0],
                "lon": [130.0],
                "elevation": [500.0],
                "azimuth_angle": [0.0],
                "boresight_angle": [35.0],
            }
        ),
    }


def _many_sites_frame() -> pd.DataFrame:
    countries = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"]
    return pd.DataFrame(
        {
            "short_site_id": [f"S{index}" for index in range(1, 13)],
            "site_name": [f"Site {index}" for index in range(1, 13)],
            "country": [country for country in countries for _ in range(2)],
        }
    )


def test_sites(monkeypatch):
    """Calibration sites are listed grouped by country."""
    client = FakeClient({"calibration_sites": _sites_frame()})
    monkeypatch.setattr(sarcalnet_cli, "_get_client", lambda: client)

    result = cli_runner.invoke(sarcalnet_cli.sarcalnet_app, ["sites"])

    assert result.exit_code == 0
    assert "SARCalNet Calibration Sites" in result.output
    assert "Australia" in result.output
    assert "Aus B" in result.output
    assert "AUSB" in result.output


def test_group_sites_by_country():
    """Sites are grouped by country preserving the fetched ordering."""
    groups = sarcalnet_cli._group_sites_by_country(_many_sites_frame())

    assert [country for country, _ in groups] == ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"]
    assert groups[0][1] == [("Site 1", "S1"), ("Site 2", "S2")]


def test_split_groups_balanced():
    """Groups are split at the country boundary closest to half the sites."""
    groups = sarcalnet_cli._group_sites_by_country(_many_sites_frame())

    left, right = sarcalnet_cli._split_groups_balanced(groups)

    assert sum(len(items) for _, items in left) == 6
    assert sum(len(items) for _, items in right) == 6
    assert [country for country, _ in left] == ["Alpha", "Beta", "Gamma"]
    assert [country for country, _ in right] == ["Delta", "Epsilon", "Zeta"]


def test_split_groups_balanced_single_group():
    """A single country group is never split."""
    groups = [("Alpha", [("Site 1", "S1")])]

    left, right = sarcalnet_cli._split_groups_balanced(groups)

    assert left == groups
    assert right == []


def test_build_sites_table_single_group_stays_single_block():
    """A single country group is rendered as a single block even when two columns are requested."""
    groups = sarcalnet_cli._group_sites_by_country(_sites_frame())

    table = sarcalnet_cli._build_sites_table(groups, two_columns=True)

    assert len(table.columns) == 2


def test_sites_two_columns(monkeypatch):
    """Wide terminals render the sites table in two blocks."""
    monkeypatch.setattr(sarcalnet_cli, "console", Console(width=140))
    client = FakeClient({"calibration_sites": _many_sites_frame()})
    monkeypatch.setattr(sarcalnet_cli, "_get_client", lambda: client)

    result = cli_runner.invoke(sarcalnet_cli.sarcalnet_app, ["sites"])

    assert result.exit_code == 0
    assert result.output.count("Site") >= 2
    assert "Site 12" in result.output


def test_sites_single_column_flag(monkeypatch):
    """The --single-column flag keeps the vertical layout."""
    monkeypatch.setattr(sarcalnet_cli, "console", Console(width=140))
    client = FakeClient({"calibration_sites": _many_sites_frame()})
    monkeypatch.setattr(sarcalnet_cli, "_get_client", lambda: client)

    two_columns = cli_runner.invoke(sarcalnet_cli.sarcalnet_app, ["sites"])
    single_column = cli_runner.invoke(sarcalnet_cli.sarcalnet_app, ["sites", "--single-column"])

    assert single_column.exit_code == 0
    assert "Site 12" in single_column.output
    assert len(single_column.output.splitlines()) > len(two_columns.output.splitlines())


def test_sites_empty(monkeypatch):
    """No sites available is reported to the user."""
    client = FakeClient({"calibration_sites": pd.DataFrame()})
    monkeypatch.setattr(sarcalnet_cli, "_get_client", lambda: client)

    result = cli_runner.invoke(sarcalnet_cli.sarcalnet_app, ["sites"])

    assert result.exit_code == 0
    assert "No calibration sites found." in result.output


def test_survey_unknown_site(monkeypatch):
    """An unknown site exits with an error."""
    client = FakeClient({"calibration_sites": pd.DataFrame()})
    monkeypatch.setattr(sarcalnet_cli, "_get_client", lambda: client)

    result = cli_runner.invoke(sarcalnet_cli.sarcalnet_app, ["survey", "XXXX"])

    assert result.exit_code == 1
    assert "Unknown calibration site" in result.output
    assert "XXXX" in result.output


def test_survey_no_surveys(monkeypatch):
    """A site without surveys exits with an error."""
    responses = _survey_frames()
    responses["calibration_surveys"] = pd.DataFrame()
    client = FakeClient(responses)
    monkeypatch.setattr(sarcalnet_cli, "_get_client", lambda: client)

    result = cli_runner.invoke(sarcalnet_cli.sarcalnet_app, ["survey", "AUSB"])

    assert result.exit_code == 1
    assert "No surveys found for" in result.output
    assert "Aus B" in result.output


def test_survey_writes_compliant_csv(monkeypatch, tmp_path):
    """A survey is converted and saved in the output directory."""
    client = FakeClient(_survey_frames())
    monkeypatch.setattr(sarcalnet_cli, "_get_client", lambda: client)

    result = cli_runner.invoke(sarcalnet_cli.sarcalnet_app, ["survey", "ausb", "-out", str(tmp_path)])

    assert result.exit_code == 0
    output_file = tmp_path.joinpath("aus_b_targets_2024-05-01.csv")
    assert output_file.exists()
    assert "Survey data saved to" in result.output

    saved = pd.read_csv(output_file)
    assert len(saved) == 1
    assert saved.loc[0, "target_name"] == "PT1"
    assert saved.loc[0, "description"] == "Aus B"
    assert saved.loc[0, "target_type"] == "CR"
    assert np.isfinite(saved.loc[0, ["x_coord_m", "y_coord_m", "z_coord_m"]].to_numpy(dtype=float)).all()


def _write_survey_json(path) -> None:
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [130.0, -30.0]},
                "properties": {
                    "target_id": "PT1",
                    "site_name": "Surat Basin",
                    "survey_date": "2024-05-01",
                    "lon": 130.0,
                    "lat": -30.0,
                    "elevation": 500.0,
                    "azimuth_angle": 0.0,
                    "boresight_angle": 35.0,
                },
            }
        ],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_convert_writes_compliant_csv(tmp_path):
    """A downloaded SARCalNet survey .json is converted next to the source file."""
    source = tmp_path.joinpath("survey.json")
    _write_survey_json(source)

    result = cli_runner.invoke(sarcalnet_cli.sarcalnet_app, ["convert", "-s", str(source)])

    assert result.exit_code == 0
    output_file = tmp_path.joinpath("survey_point_target.csv")
    assert output_file.exists()

    saved = pd.read_csv(output_file)
    assert len(saved) == 1
    assert saved.loc[0, "target_name"] == "PT1"
    assert saved.loc[0, "description"] == "Surat Basin"
    assert saved.loc[0, "target_type"] == "CR"


def test_convert_with_product_date(tmp_path):
    """The product date selects the latest survey on or before it."""
    source = tmp_path.joinpath("survey.json")
    _write_survey_json(source)
    output_dir = tmp_path.joinpath("output")
    output_dir.mkdir()

    result = cli_runner.invoke(
        sarcalnet_cli.sarcalnet_app,
        ["convert", "-s", str(source), "-d", "2024-06-01 00:00:00", "-out", str(output_dir)],
    )

    assert result.exit_code == 0
    assert output_dir.joinpath("survey_point_target.csv").exists()

    saved = pd.read_csv(output_dir.joinpath("survey_point_target.csv"))
    assert len(saved) == 1
    assert saved.loc[0, "target_name"] == "PT1"
