# SPDX-FileCopyrightText: Aresys S.r.l. <info@aresys.it>
# SPDX-License-Identifier: MIT

"""Command Line Interface for the SARCalNet calibration database."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from sct.cli import common
from sct.io.point_target_manager import convert_sarcalnet_db_query_to_compliant_csv
from sct.web_scraping.sarcalnet import (
    SARCALNET_CLIENT_ID_ENV,
    SARCALNET_CLIENT_SECRET_ENV,
    UnknownSARCalNetSite,
    get_calibration_site,
    get_calibration_sites,
    get_client,
    get_latest_site_survey,
)

console = Console()

sarcalnet_app = typer.Typer(
    name="sarcalnet",
    help="Query the SARCalNet calibration database.",
    context_settings={"help_option_names": ["-h", "--help"]},
)

SiteIdArgument = Annotated[
    str,
    typer.Argument(
        ...,
        help="Calibration site short ID, e.g. AUSB or OKLA.",
    ),
]

SurveyDateOption = Annotated[
    datetime | None,
    typer.Option(
        "--date",
        "-d",
        formats=["%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"],
        help="Return the latest survey on or before this date/time. Example: 2025-06-01",
    ),
]


def _get_client():
    """Create a SARCalNet client, prompting for credentials when not set in the environment."""
    client_id = os.getenv(SARCALNET_CLIENT_ID_ENV)
    client_secret = os.getenv(SARCALNET_CLIENT_SECRET_ENV)

    if not client_id:
        client_id = typer.prompt("SARCalNet client ID")

    if not client_secret:
        client_secret = typer.prompt(
            "SARCalNet client secret (input hidden)",
            hide_input=True,
        )

    return get_client(client_id=client_id, client_secret=client_secret)


@sarcalnet_app.command("sites")
def list_sites() -> None:
    """List all SARCalNet calibration sites grouped by country."""
    client = _get_client()

    with console.status(
        "[cyan]Fetching calibration sites...[/cyan]",
        spinner="dots",
    ):
        sites = get_calibration_sites(client)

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

        # country separator
        if country != current_country:
            if current_country is not None:
                table.add_row("", "")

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


@sarcalnet_app.command("survey")
def get_site_survey(
    site_id: SiteIdArgument,
    date: SurveyDateOption = None,
    output_directory: common.OutputDirectoryOption = None,
) -> None:
    """Get the latest survey for a calibration site.

    Without --date, returns the latest available survey.

    With --date, returns the latest survey on or before that date.
    """
    client = _get_client()
    site_id = site_id.upper()
    output_dir = Path.cwd() if output_directory is None else output_directory

    with console.status(
        f"[cyan]Fetching survey data for {site_id} site...[/cyan]",
        spinner="dots",
    ):
        try:
            site = get_calibration_site(client, site_id)
        except UnknownSARCalNetSite:
            console.print(f"[red]Unknown calibration site:[/red] {site_id}")
            raise typer.Exit(code=1) from None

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
    measurement_date = df["measurement_date"].iloc[0]
    filename = output_dir.joinpath(
        f"{site['site_name'].lower().replace(' ', '_')}_targets_"
        + f"{str(measurement_date.isoformat()).split('T')[0]}.csv"
    )
    df.to_csv(
        filename,
        index=False,
    )
    console.print(f"Survey data saved to {filename}")
