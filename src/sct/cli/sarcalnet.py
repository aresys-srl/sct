# SPDX-FileCopyrightText: Aresys S.r.l. <info@aresys.it>
# SPDX-License-Identifier: MIT

"""Command Line Interface for the SARCalNet calibration database."""

from __future__ import annotations

import os
from datetime import datetime
from itertools import zip_longest
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer
from perseo_core.timing import PreciseDateTime
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from sct.cli import common
from sct.io.point_target_manager import (
    convert_sarcalnet_db_query_to_compliant_csv,
    convert_sarcalnet_geojson_to_compliant_csv,
)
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

SARCALNET_SITES_TITLE = "SARCalNet Calibration Sites"
SITE_COLUMN_MIN_WIDTH = 28
COLUMN_SPACER_WIDTH = 3
MIN_TWO_COLUMN_WIDTH = 90

sarcalnet_app = typer.Typer(
    name="sarcalnet",
    help="Query the SARCalNet calibration database.",
    context_settings={"help_option_names": ["-h", "--help"]},
)

SarcalNetGroups = list[tuple[str, list[tuple[str, str]]]]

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

SurveySourceOption = Annotated[
    Path,
    typer.Option(
        ...,
        "--source",
        "-s",
        exists=True,
        dir_okay=False,
        file_okay=True,
        resolve_path=True,
        help="Path to the downloaded SARCalNet survey .json",
    ),
]

ProductDateOption = Annotated[
    datetime | None,
    typer.Option(
        "--date",
        "-d",
        help='Product acquisition date in "%Y-%m-%d %H:%M:%S" format',
    ),
]

SingleColumnOption = Annotated[
    bool,
    typer.Option(
        "--single-column",
        "-sc",
        help="Render the calibration sites list in a single vertical column.",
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


def _group_sites_by_country(sites: pd.DataFrame) -> SarcalNetGroups:
    """Group calibration sites by country, preserving the database ordering."""
    groups: SarcalNetGroups = []

    for _, site in sites.iterrows():
        country = str(site["country"]) if pd.notna(site["country"]) else "Unknown"

        if not groups or groups[-1][0] != country:
            groups.append((country, []))

        groups[-1][1].append((str(site["site_name"]), str(site["short_site_id"])))

    return groups


def _split_groups_balanced(groups: SarcalNetGroups) -> tuple[SarcalNetGroups, SarcalNetGroups]:
    """Split country groups in two halves at the boundary closest to half the sites."""
    if len(groups) < 2:
        return groups, []

    total_sites = sum(len(items) for _, items in groups)
    best_index = 1
    best_delta: int | None = None
    left_sites = 0

    for index, (_, items) in enumerate(groups[:-1], start=1):
        left_sites += len(items)
        delta = abs(2 * left_sites - total_sites)
        if best_delta is None or delta < best_delta:
            best_delta = delta
            best_index = index

    return groups[:best_index], groups[best_index:]


def _block_rows(groups: SarcalNetGroups) -> list[tuple[str, str]]:
    """Render country groups as (site, ID) table rows with headings and separators."""
    rows: list[tuple[str, str]] = []

    for group_index, (country, items) in enumerate(groups):
        if group_index:
            rows.append(("", ""))

        rows.append((f"[bold cyan]{country}[/bold cyan]", ""))
        rows.extend((f"    {name}", site_id) for name, site_id in items)

    return rows


def _build_sites_table(groups: SarcalNetGroups, *, two_columns: bool) -> Table:
    """Build the calibration sites table, optionally splitting it in two blocks."""
    table = Table(
        title=SARCALNET_SITES_TITLE,
        title_style="bold cyan",
        show_header=True,
        header_style="bold",
        box=None,
        padding=(0, 1),
    )

    table.add_column(
        "Site",
        style="white",
        min_width=SITE_COLUMN_MIN_WIDTH,
    )

    table.add_column(
        "ID",
        style="bold green",
        no_wrap=True,
    )

    if not two_columns or len(groups) < 2:
        for row in _block_rows(groups):
            table.add_row(*row)

        return table

    left_groups, right_groups = _split_groups_balanced(groups)
    left_rows = _block_rows(left_groups)
    right_rows = _block_rows(right_groups)

    table.add_column("", width=COLUMN_SPACER_WIDTH)
    table.add_column(
        "Site",
        style="white",
        min_width=SITE_COLUMN_MIN_WIDTH,
    )
    table.add_column(
        "ID",
        style="bold green",
        no_wrap=True,
    )

    for left_row, right_row in zip_longest(left_rows, right_rows, fillvalue=("", "")):
        table.add_row(*left_row, "", *right_row)

    return table


@sarcalnet_app.command("sites")
def list_sites(single_column: SingleColumnOption = False) -> None:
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

    groups = _group_sites_by_country(sites)
    two_columns = not single_column and console.width >= MIN_TWO_COLUMN_WIDTH

    console.print(_build_sites_table(groups, two_columns=two_columns))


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


@sarcalnet_app.command("convert")
def convert_survey(
    source: SurveySourceOption,
    product_date: ProductDateOption = None,
    output_directory: common.OutputDirectoryOption = None,
) -> None:
    """Convert a downloaded SARCalNet survey .json file to a SCT compliant .csv file.

    The product date can be provided to select the closest survey available, otherwise
    the latest survey is selected.
    """
    if output_directory is None:
        output_directory = source.parent

    acq_date = None
    if product_date is not None:
        acq_date = PreciseDateTime.from_numeric_datetime(
            product_date.year,
            product_date.month,
            product_date.day,
            product_date.hour,
            product_date.minute,
            product_date.second,
        )

    typer.echo("Converting SARCalNet survey target locations dataset to SCT .csv compliant format...")
    survey_data = convert_sarcalnet_geojson_to_compliant_csv(surveys=source, product_date=acq_date)
    outfile = output_directory.joinpath("survey_point_target.csv")
    survey_data.to_csv(outfile, index=False)
    typer.echo(f"Output file can be found here {outfile}.")
