# SPDX-FileCopyrightText: Aresys S.r.l. <info@aresys.it>
# SPDX-License-Identifier: MIT

"""SCT: SARCALNET CLI Tool"""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
from typing import Optional

import pandas as pd
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from xcube_geodb.core.geodb import GeoDBClient

from sct.cli import common
from sct.io.point_target_manager import convert_sarcalnet_db_query_to_compliant_csv

CLIENT_ID = "e2ff7ff74bae4f519412795e6b64f465"
CLIENT_SECRET = "48715e30953940adac1331bf215dceb9"

app = typer.Typer(
    name="sarcalnet",
    help="CLI for querying the SARCalNet calibration database.",
    add_completion=False,
)

console = Console()


def get_credentials():
    client_id = os.getenv("SARCALNET_CLIENT_ID")
    client_secret = os.getenv("SARCALNET_CLIENT_SECRET")

    if not client_id:
        client_id = typer.prompt("SARCalNet client ID")

    if not client_secret:
        client_secret = typer.prompt(
            "SARCalNet client secret (input hidden)",
            hide_input=True,
        )

    return client_id, client_secret


def get_client() -> GeoDBClient:
    """Create the SARCalNet GeoDB client."""
    client_id, client_secret = get_credentials()
    return GeoDBClient(
        client_id=client_id,
        client_secret=client_secret,
        server_url="https://xcube-geodb.brockmann-consult.de",
        auth_domain=("https://winchester.production.brockmann-consult.de/winchester"),
    )


def get_sites(client: GeoDBClient) -> pd.DataFrame:
    return client.get_collection_pg(
        "calibration_sites",
        select="short_site_id,site_name,country",
        order="country ASC,site_name ASC",
        database="sarcalnet",
    )


def get_site(
    client: GeoDBClient,
    site_id: str,
) -> pd.DataFrame:

    site_id = site_id.upper()

    return client.get_collection_pg(
        "calibration_sites",
        select=("short_site_id,site_name,country,primary_sensor,primary_target_type_id"),
        where=f"short_site_id = '{site_id}'",
        limit=1,
        database="sarcalnet",
    )


def get_site_targets(
    client: GeoDBClient,
    site_id: str,
) -> pd.DataFrame:

    site_id = site_id.upper()

    return client.get_collection_pg(
        "calibration_targets",
        select="target_id",
        where=f"short_site_id = '{site_id}'",
        database="sarcalnet",
    )


def get_latest_site_survey(
    client: GeoDBClient,
    site_id: str,
    before: Optional[datetime] = None,
) -> pd.DataFrame:
    targets = get_site_targets(client, site_id)

    if targets.empty:
        return pd.DataFrame()

    target_ids = targets["target_id"].dropna().astype(str).tolist()

    target_list = ", ".join(f"'{target_id.replace(chr(39), chr(39) * 2)}'" for target_id in target_ids)

    where = f"target_id IN ({target_list})"

    if before is not None:
        where += f" AND survey_date <= '{before.isoformat()}'"

    surveys = client.get_collection_pg(
        "calibration_surveys",
        select=(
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
        ),
        where=where,
        order="survey_date DESC",
        database="sarcalnet",
    )

    if surveys.empty:
        return surveys

    # One latest survey per target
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


@app.callback()
def main():
    """
    SARCalNet command-line interface.
    """
    pass


@app.command()
def sites():
    """
    List all SARCalNet calibration sites grouped by country.
    """

    client = get_client()

    with console.status(
        "[cyan]Fetching calibration sites...[/cyan]",
        spinner="dots",
    ):
        sites = get_sites(client)

        if sites.empty:
            console.print("[yellow]No calibration sites found.[/yellow]")
            raise typer.Exit()

        table = Table(
            title="SARCalNet Calibration Sites",
            title_style="bold cyan",
            show_header=True,
            header_style="bold",
            box=None,
            padding=(0, 1),
        )

        table.add_column(
            "Site",
            style="white",
            min_width=35,
        )

        table.add_column(
            "ID",
            style="bold green",
            no_wrap=True,
        )

        current_country = None

        for _, site in sites.iterrows():
            country = str(site["country"]) if pd.notna(site["country"]) else "Unknown"

            # Country separator
            if country != current_country:
                if current_country is not None:
                    table.add_row(
                        "",
                        "",
                    )
                # Country heading
                table.add_row(
                    f"[bold cyan]{country}[/bold cyan]",
                    "",
                )

                current_country = country

            table.add_row(
                f"    {site['site_name']}",
                str(site["short_site_id"]),
            )

        console.print(table)


@app.command()
def survey(
    site_id: str = typer.Argument(
        ...,
        help="Calibration site short ID, e.g. AUSB or OKLA.",
    ),
    date: Optional[datetime] = typer.Option(
        None,
        "--date",
        "-d",
        formats=["%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"],
        help=("Return the latest survey on or before this date/time. Example: 2025-06-01"),
    ),
    output_dir: common.OutputDirectoryOption = None,
):
    """
    Get the latest survey for a calibration site.

    Without --date, returns the latest available survey.

    With --date, returns the latest survey on or before that date.
    """

    client = get_client()
    site_id = site_id.upper()
    if output_dir is None:
        output_dir = Path.cwd()

    with console.status(
        f"[cyan]Fetching survey data for {site_id} site...[/cyan]",
        spinner="dots",
    ):
        sites = get_site(client, site_id)

        if sites.empty:
            console.print(f"[red]Unknown calibration site:[/red] {site_id}")
            raise typer.Exit(code=1)

        site = sites.iloc[0]

        surveys = get_latest_site_survey(
            client,
            site_id,
            before=date,
        )

    if surveys.empty:
        if date is None:
            message = f"No surveys found for [bold]{site['site_name']}[/bold]."
        else:
            message = f"No survey found for [bold]{site['site_name']}[/bold] on or before {date.date()}."
        console.print(
            Panel(
                message,
                title="SARCalNet",
                border_style="yellow",
            )
        )
        raise typer.Exit(code=1)

    df = convert_sarcalnet_db_query_to_compliant_csv(surveys, site["site_name"])
    filename = output_dir.joinpath(
        f"{site['site_name'].lower().replace(' ', '_')}_targets_"
        + f"{str(df['measurement_date'].iloc[0]).split(' ')[0]}.csv"
    )
    df.to_csv(
        filename,
        index=False,
    )
    console.print(f"Survey data saved to {filename}")


if __name__ == "__main__":
    app()
