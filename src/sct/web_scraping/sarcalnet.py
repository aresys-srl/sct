# SPDX-FileCopyrightText: Aresys S.r.l. <info@aresys.it>
# SPDX-License-Identifier: MIT

"""SARCalNet calibration database access utilities."""

from __future__ import annotations

import os
from datetime import datetime
from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    from xcube_geodb.core.geodb import GeoDBClient

SARCALNET_DATABASE = "sarcalnet"
SARCALNET_SERVER_URL = "https://xcube-geodb.brockmann-consult.de"
SARCALNET_AUTH_DOMAIN = "https://winchester.production.brockmann-consult.de/winchester"
SARCALNET_CLIENT_ID_ENV = "SARCALNET_CLIENT_ID"
SARCALNET_CLIENT_SECRET_ENV = "SARCALNET_CLIENT_SECRET"

_SITE_SURVEY_COLUMNS = (
    "id,"
    "target_id,"
    "survey_date,"
    "lat,"
    "lon,"
    "elevation,"
    "position_accuracy,"
    "crs,"
    "azimuth_angle,"
    "boresight_angle,"
    "tilt_angle,"
    "pointing_accuracy,"
    "measurement_method,"
    "offset_method,"
    "applied_corrections,"
    "gnss_measurement_duration,"
    "photo_link,"
    "report_status"
)


class SARCalNetError(RuntimeError):
    """Base exception for SARCalNet database access errors."""


class MissingSARCalNetCredentials(SARCalNetError):
    """SARCalNet client credentials are not available."""


class UnknownSARCalNetSite(SARCalNetError):
    """The requested SARCalNet calibration site does not exist."""


def _sql_string(value: str) -> str:
    """Return the given value as an escaped SQL string literal."""
    return "'" + value.replace("'", "''") + "'"


def _resolve_credentials(client_id: str | None, client_secret: str | None) -> tuple[str, str]:
    """Resolve SARCalNet credentials from arguments or environment variables.

    Parameters
    ----------
    client_id : str | None
        client ID, if None the ``SARCALNET_CLIENT_ID`` environment variable is used
    client_secret : str | None
        client secret, if None the ``SARCALNET_CLIENT_SECRET`` environment variable is used

    Returns
    -------
    tuple[str, str]
        resolved client ID and client secret

    Raises
    ------
    MissingSARCalNetCredentials
        if either credential is not available
    """
    client_id = client_id or os.getenv(SARCALNET_CLIENT_ID_ENV)
    client_secret = client_secret or os.getenv(SARCALNET_CLIENT_SECRET_ENV)

    missing = [
        name
        for name, value in (
            (SARCALNET_CLIENT_ID_ENV, client_id),
            (SARCALNET_CLIENT_SECRET_ENV, client_secret),
        )
        if not value
    ]
    if missing:
        raise MissingSARCalNetCredentials(f"Missing SARCalNet credentials: {', '.join(missing)}")

    return client_id, client_secret


def get_client(client_id: str | None = None, client_secret: str | None = None) -> GeoDBClient:
    """Create the SARCalNet GeoDB client.

    Parameters
    ----------
    client_id : str | None
        client ID, if None the ``SARCALNET_CLIENT_ID`` environment variable is used
    client_secret : str | None
        client secret, if None the ``SARCALNET_CLIENT_SECRET`` environment variable is used

    Returns
    -------
    GeoDBClient
        SARCalNet GeoDB client

    Raises
    ------
    MissingSARCalNetCredentials
        if either credential is not available
    """
    client_id, client_secret = _resolve_credentials(client_id, client_secret)

    # imported lazily so that CLI help and non-SARCalNet commands stay fast
    from xcube_geodb.core.geodb import GeoDBClient

    return GeoDBClient(
        client_id=client_id,
        client_secret=client_secret,
        server_url=SARCALNET_SERVER_URL,
        auth_domain=SARCALNET_AUTH_DOMAIN,
    )


def get_calibration_sites(client: GeoDBClient) -> pd.DataFrame:
    """Retrieve all SARCalNet calibration sites.

    Parameters
    ----------
    client : GeoDBClient
        SARCalNet GeoDB client

    Returns
    -------
    pd.DataFrame
        calibration sites with ``short_site_id``, ``site_name`` and ``country`` columns
    """
    return client.get_collection_pg(
        "calibration_sites",
        select="short_site_id,site_name,country",
        order="country ASC,site_name ASC",
        database=SARCALNET_DATABASE,
    )


def get_calibration_site(client: GeoDBClient, site_id: str) -> pd.Series:
    """Retrieve a SARCalNet calibration site by its short ID.

    Parameters
    ----------
    client : GeoDBClient
        SARCalNet GeoDB client
    site_id : str
        calibration site short ID, e.g. ``AUSB`` or ``OKLA``

    Returns
    -------
    pd.Series
        calibration site data

    Raises
    ------
    UnknownSARCalNetSite
        if the site does not exist
    """
    site_id = site_id.upper()

    sites = client.get_collection_pg(
        "calibration_sites",
        select="short_site_id,site_name,country,primary_sensor,primary_target_type_id",
        where=f"short_site_id = {_sql_string(site_id)}",
        limit=1,
        database=SARCALNET_DATABASE,
    )

    if sites.empty:
        raise UnknownSARCalNetSite(f"Unknown SARCalNet calibration site: {site_id}")

    return sites.iloc[0]


def get_site_targets(client: GeoDBClient, site_id: str) -> pd.DataFrame:
    """Retrieve the calibration targets belonging to a SARCalNet site.

    Parameters
    ----------
    client : GeoDBClient
        SARCalNet GeoDB client
    site_id : str
        calibration site short ID, e.g. ``AUSB`` or ``OKLA``

    Returns
    -------
    pd.DataFrame
        calibration targets with a ``target_id`` column
    """
    return client.get_collection_pg(
        "calibration_targets",
        select="target_id",
        where=f"short_site_id = {_sql_string(site_id.upper())}",
        database=SARCALNET_DATABASE,
    )


def get_latest_site_survey(
    client: GeoDBClient,
    site_id: str,
    before: datetime | None = None,
) -> pd.DataFrame:
    """Retrieve the latest survey of each target of a SARCalNet calibration site.

    Parameters
    ----------
    client : GeoDBClient
        SARCalNet GeoDB client
    site_id : str
        calibration site short ID, e.g. ``AUSB`` or ``OKLA``
    before : datetime | None
        if provided, only surveys on or before this date are considered, by default None

    Returns
    -------
    pd.DataFrame
        latest survey per target, empty if the site has no targets or surveys
    """
    targets = get_site_targets(client, site_id)

    if targets.empty:
        return pd.DataFrame()

    target_ids = targets["target_id"].dropna().astype(str).tolist()
    target_list = ", ".join(_sql_string(target_id) for target_id in target_ids)

    where = f"target_id IN ({target_list})"
    if before is not None:
        where += f" AND survey_date <= {_sql_string(before.isoformat())}"

    surveys = client.get_collection_pg(
        "calibration_surveys",
        select=_SITE_SURVEY_COLUMNS,
        where=where,
        order="survey_date DESC",
        database=SARCALNET_DATABASE,
    )

    if surveys.empty:
        return surveys

    # keep only the latest survey per target
    surveys["survey_date"] = pd.to_datetime(surveys["survey_date"])
    surveys = (
        surveys.sort_values(
            ["target_id", "survey_date"],
            ascending=[True, False],
        )
        .drop_duplicates(
            subset="target_id",
            keep="first",
        )
        .reset_index(drop=True)
    )

    return surveys
