# SPDX-FileCopyrightText: Aresys S.r.l. <info@aresys.it>
# SPDX-License-Identifier: MIT

"""Testing SARCalNet database utilities."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest

from sct.web_scraping import sarcalnet


class FakeClient:
    """Minimal GeoDB client stub returning canned collection data."""

    def __init__(self, responses: dict[str, pd.DataFrame] | None = None) -> None:
        self.responses = responses or {}
        self.calls: list[tuple[str, dict]] = []

    def get_collection(self, collection: str, **kwargs) -> pd.DataFrame:
        self.calls.append((collection, kwargs))
        return self.responses.get(collection, pd.DataFrame()).copy()


def test_get_client_uses_environment_credentials(monkeypatch):
    """Credentials are read from the environment when not explicitly provided."""
    import xcube_geodb.core.geodb as geodb_module

    recorded = {}

    class FakeGeoDBClient:
        def __init__(self, **kwargs):
            recorded.update(kwargs)

    monkeypatch.setattr(geodb_module, "GeoDBClient", FakeGeoDBClient)
    monkeypatch.setenv(sarcalnet.SARCALNET_CLIENT_ID_ENV, "env-id")
    monkeypatch.setenv(sarcalnet.SARCALNET_CLIENT_SECRET_ENV, "env-secret")

    sarcalnet.get_client()

    assert recorded["client_id"] == "env-id"
    assert recorded["client_secret"] == "env-secret"
    assert recorded["server_url"] == sarcalnet.SARCALNET_SERVER_URL
    assert recorded["auth_domain"] == sarcalnet.SARCALNET_AUTH_DOMAIN


def test_get_client_explicit_credentials_override_environment(monkeypatch):
    """Explicit credentials take precedence over environment variables."""
    import xcube_geodb.core.geodb as geodb_module

    recorded = {}

    class FakeGeoDBClient:
        def __init__(self, **kwargs):
            recorded.update(kwargs)

    monkeypatch.setattr(geodb_module, "GeoDBClient", FakeGeoDBClient)
    monkeypatch.setenv(sarcalnet.SARCALNET_CLIENT_ID_ENV, "env-id")
    monkeypatch.setenv(sarcalnet.SARCALNET_CLIENT_SECRET_ENV, "env-secret")

    sarcalnet.get_client(client_id="arg-id", client_secret="arg-secret")

    assert recorded["client_id"] == "arg-id"
    assert recorded["client_secret"] == "arg-secret"


def test_get_client_missing_credentials(monkeypatch):
    """A specific error is raised when credentials are not available."""
    monkeypatch.delenv(sarcalnet.SARCALNET_CLIENT_ID_ENV, raising=False)
    monkeypatch.delenv(sarcalnet.SARCALNET_CLIENT_SECRET_ENV, raising=False)

    with pytest.raises(sarcalnet.MissingSARCalNetCredentials):
        sarcalnet.get_client()


def test_get_calibration_sites():
    """Calibration sites are queried with the expected PostgREST query."""
    sites = pd.DataFrame(
        {
            "short_site_id": ["AUSB", "OKLA"],
            "site_name": ["Aus B", "Okla"],
            "country": ["Australia", "United States"],
        }
    )
    client = FakeClient({"calibration_sites": sites})

    result = sarcalnet.get_calibration_sites(client)

    assert len(result) == 2
    collection, kwargs = client.calls[0]
    assert collection == "calibration_sites"
    assert kwargs["query"] == "select=short_site_id,site_name,country&order=country.asc,site_name.asc"
    assert kwargs["database"] == sarcalnet.SARCALNET_DATABASE


def test_get_calibration_site():
    """A single calibration site is looked up by its upper-cased short ID."""
    sites = pd.DataFrame(
        {
            "short_site_id": ["AUSB"],
            "site_name": ["Aus B"],
            "country": ["Australia"],
        }
    )
    client = FakeClient({"calibration_sites": sites})

    site = sarcalnet.get_calibration_site(client, "ausb")

    assert site["site_name"] == "Aus B"
    _, kwargs = client.calls[0]
    assert "short_site_id=eq.AUSB" in kwargs["query"]
    assert "limit=1" in kwargs["query"]


def test_get_calibration_site_unknown():
    """An unknown site raises a specific error."""
    client = FakeClient({"calibration_sites": pd.DataFrame()})

    with pytest.raises(sarcalnet.UnknownSARCalNetSite):
        sarcalnet.get_calibration_site(client, "XXXX")


def test_get_latest_site_survey():
    """Only the latest survey per target is returned."""
    targets = pd.DataFrame({"target_id": ["A", "B"]})
    surveys = pd.DataFrame(
        {
            "target_id": ["A", "A", "B"],
            "survey_date": pd.to_datetime(["2020-01-01", "2023-01-01", "2021-01-01"]),
        }
    )
    client = FakeClient(
        {
            "calibration_targets": targets,
            "calibration_surveys": surveys,
        }
    )

    result = sarcalnet.get_latest_site_survey(client, "ausb")

    assert len(result) == 2
    assert result.loc[result["target_id"] == "A", "survey_date"].iloc[0] == pd.Timestamp("2023-01-01")
    assert result.loc[result["target_id"] == "B", "survey_date"].iloc[0] == pd.Timestamp("2021-01-01")
    _, kwargs = client.calls[1]
    assert "target_id=in.(A,B)" in kwargs["query"]
    assert "order=survey_date.desc" in kwargs["query"]


def test_get_latest_site_survey_before_date():
    """The reference date is added as a PostgREST filter."""
    targets = pd.DataFrame({"target_id": ["A"]})
    surveys = pd.DataFrame(
        {
            "target_id": ["A"],
            "survey_date": pd.to_datetime(["2023-01-01"]),
        }
    )
    client = FakeClient(
        {
            "calibration_targets": targets,
            "calibration_surveys": surveys,
        }
    )

    sarcalnet.get_latest_site_survey(client, "AUSB", before=datetime(2024, 1, 1))

    _, kwargs = client.calls[1]
    assert "survey_date=lte.2024-01-01T00:00:00" in kwargs["query"]


def test_postgrest_literal_quotes_reserved_values():
    """Values containing PostgREST reserved characters are quoted and escaped."""
    assert sarcalnet._postgrest_literal("AUSB") == "AUSB"
    assert sarcalnet._postgrest_literal("A,B") == '"A,B"'
    assert sarcalnet._postgrest_literal('A"B') == '"A\\"B"'
    assert sarcalnet._postgrest_in(["A", "B,C"]) == 'in.(A,"B,C")'


def test_get_latest_site_survey_no_targets():
    """No targets means no survey query is performed."""
    client = FakeClient({"calibration_targets": pd.DataFrame()})

    result = sarcalnet.get_latest_site_survey(client, "AUSB")

    assert result.empty
    assert len(client.calls) == 1


def test_get_latest_site_survey_no_surveys():
    """An empty survey result is returned as is."""
    client = FakeClient(
        {
            "calibration_targets": pd.DataFrame({"target_id": ["A"]}),
            "calibration_surveys": pd.DataFrame(),
        }
    )

    result = sarcalnet.get_latest_site_survey(client, "AUSB")

    assert result.empty
