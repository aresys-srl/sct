# SPDX-FileCopyrightText: Aresys S.r.l. <info@aresys.it>
# SPDX-License-Identifier: MIT

"""SARCalNet calibration database access utilities."""

from __future__ import annotations

import os
from collections.abc import Sequence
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


def _postgrest_literal(value: str) -> str:
    """Return the given value as a PostgREST filter literal.

    Values containing PostgREST reserved characters are double quoted, as required by
    the ``in.(...)`` syntax.
    """
    if any(char in value for char in ',()"'):
        return '"' + value.replace('"', '\\"') + '"'

    return value


def _postgrest_in(values: Sequence[str]) -> str:
    """Return the given values as a PostgREST ``in.(...)`` filter operator."""
    return "in.(" + ",".join(_postgrest_literal(value) for value in values) + ")"


def _query_collection(
    client: GeoDBClient,
    collection: str,
    *,
    select: str,
    filters: Sequence[str] = (),
    order: str | None = None,
    limit: int | None = None,
) -> pd.DataFrame:
    """Query a SARCalNet collection through the PostgREST interface.

    ``GeoDBClient.get_collection_pg`` is deliberately not used here: it checks the
    availability of the remote stored procedure by downloading the whole (several MB)
    PostgREST OpenAPI document for every new client instance, which takes minutes on
    slow connections while the query itself takes a few seconds.
    """
    query = [f"select={select}", *filters]

    if order:
        query.append(f"order={order}")

    if limit:
        query.append(f"limit={limit}")

    return client.get_collection(
        collection,
        query="&".join(query),
        database=SARCALNET_DATABASE,
    )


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
    return _query_collection(
        client,
        "calibration_sites",
        select="short_site_id,site_name,country",
        order="country.asc,site_name.asc",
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

    sites = _query_collection(
        client,
        "calibration_sites",
        select="short_site_id,site_name,country,primary_sensor,primary_target_type_id",
        filters=[f"short_site_id=eq.{_postgrest_literal(site_id)}"],
        limit=1,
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
    return _query_collection(
        client,
        "calibration_targets",
        select="target_id",
        filters=[f"short_site_id=eq.{_postgrest_literal(site_id.upper())}"],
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

    filters = [f"target_id={_postgrest_in(target_ids)}"]
    if before is not None:
        filters.append(f"survey_date=lte.{before.isoformat()}")

    surveys = _query_collection(
        client,
        "calibration_surveys",
        select=_SITE_SURVEY_COLUMNS,
        filters=filters,
        order="survey_date.desc",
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
