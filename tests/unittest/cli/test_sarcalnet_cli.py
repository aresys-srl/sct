# SPDX-FileCopyrightText: Aresys S.r.l. <info@aresys.it>
# SPDX-License-Identifier: MIT

"""SCT SARCalNet CLI unit tests."""

from __future__ import annotations

import pandas as pd
from typer.testing import CliRunner

from sct.cli import sarcalnet as sarcalnet_cli

cli_runner = CliRunner()


class FakeClient:
    """Minimal GeoDB client stub returning canned collection data."""

    def __init__(self, responses: dict[str, pd.DataFrame] | None = None) -> None:
        self.responses = responses or {}
        self.calls: list[tuple[str, dict]] = []

    def get_collection_pg(self, collection: str, **kwargs) -> pd.DataFrame:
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
    assert not pd.isna(saved.loc[0, "x_coord_m"])
