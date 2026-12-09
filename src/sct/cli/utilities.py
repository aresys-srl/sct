# SPDX-FileCopyrightText: Aresys S.r.l. <info@aresys.it>
# SPDX-License-Identifier: MIT

"""Command Line Interface auxiliary utilities."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import click
import typer
from perseo_core.timing import PreciseDateTime
from perseo_perturbations.atmospheric.ionosphere import IonosphericAnalysisCenters
from perseo_perturbations.atmospheric.troposphere import TroposphericGRIDResolution
from rich_click import RichGroup
from rich_click.rich_panel import RichCommandPanel
from typer.main import get_command

from sct.cli import common
from sct.cli._typer_bridge import invoke_with_typer_bridge
from sct.cli.sarcalnet import sarcalnet_app
from sct.io.point_target_manager import convert_rosamond_file_to_compliant_csv
from sct.web_scraping.cddis_downloader import InvalidCDDISRequest
from sct.web_scraping.ionosphere_tec_map_downloader import download_ionospheric_tec_maps
from sct.web_scraping.troposphere_maps_downloader import download_tropospheric_products

CALIBRATION_SITES_PANEL = "Calibration Sites"
ATMOSPHERIC_PRODUCTS_PANEL = "Atmospheric Products"

# Staging apps: commands are declared here and then lifted into the rich help group
# below, so that they can be listed in dedicated panels.
_calibration_sites_app = typer.Typer(add_completion=False)
_atmospheric_products_app = typer.Typer(add_completion=False)

_calibration_sites_app.add_typer(sarcalnet_app, name="sarcalnet")

DateOption = Annotated[
    datetime,
    typer.Option(
        ...,
        "--date",
        "-d",
        help='Reference date in "%Y-%m-%d %H:%M:%S" format',
    ),
]

RosamondSourceOption = Annotated[
    Path,
    typer.Option(
        ...,
        "--source",
        "-s",
        exists=True,
        dir_okay=False,
        file_okay=True,
        resolve_path=True,
        help="Path to the downloaded Rosamond dataset .csv",
    ),
]

AnalysisCenterOption = Annotated[
    str,
    typer.Option(
        ...,
        "--analysis-center",
        "-c",
        help="TEC Map analysis center, one of [COD, COR, EHR, ESA, ESR, IGR, IGS, JPL, UPC, UHR, UPR, UQR]",
    ),
]

EmailOption = Annotated[
    str,
    typer.Option(
        ...,
        "--email",
        "-e",
        help="Authentication e-mail used to login to the CDDIS archive",
    ),
]

ResolutionOption = Annotated[
    str,
    typer.Option(
        ...,
        "--resolution",
        "-r",
        help="Grid resolution for the VMF3 map, one of [FINE, COARSE]",
    ),
]


@_calibration_sites_app.command("rosamond-pt-converter")
def convert_rosamond_csv(
    source: RosamondSourceOption,
    date: DateOption,
    output_directory: common.OutputDirectoryOption = None,
) -> None:
    """Convert downloaded Rosamond Point Targets dataset .csv file to SCT compliant .csv file."""
    if output_directory is None:
        output_directory = source.parent

    acq_date = PreciseDateTime.from_numeric_datetime(
        date.year,
        date.month,
        date.day,
        date.hour,
        date.minute,
        date.second,
    )

    typer.echo("Converting original Rosamond dataset to SCT .csv compliant format...")
    rosamond_data = convert_rosamond_file_to_compliant_csv(df=source, measurement_date=acq_date)
    outfile = output_directory.joinpath("rosamond_point_target.csv")
    rosamond_data.to_csv(outfile, index=False)
    typer.echo(f"Output file can be found here {outfile}.")


@_atmospheric_products_app.command("iono-downloader")
def download_ionex_tec_maps(
    date: DateOption,
    analysis_center: AnalysisCenterOption,
    email: EmailOption,
    output_directory: common.OutputDirectoryOption,
) -> None:
    """Download IONEX TEC maps from NASA/CDDIS archive."""
    try:
        center = IonosphericAnalysisCenters[analysis_center.upper()]
    except KeyError as err:
        typer.echo("Wrong center name. Check the --help section to see available analysis centers")
        raise typer.Abort() from err

    typer.echo("Downloading IONEX TEC maps from NASA/CDDIS archive...")
    acq_date = PreciseDateTime.from_numeric_datetime(
        date.year,
        date.month,
        date.day,
        date.hour,
        date.minute,
        date.second,
    )
    try:
        outfile = download_ionospheric_tec_maps(
            acq_date=acq_date,
            center=center,
            auth_email=email,
            output_dir=output_directory,
        )
        typer.echo(f"Output file can be found here {outfile}.")
    except InvalidCDDISRequest as err:
        typer.echo("ERROR: Invalid Request. Invalid e-mail or file requested does not exist.")
        raise typer.Abort() from err


@_atmospheric_products_app.command("tropo-downloader")
def download_tropospheric_vmf3_maps(
    date: DateOption,
    resolution: ResolutionOption,
    output_directory: common.OutputDirectoryOption,
) -> None:
    """Download VMF3 Tropospheric Products."""

    try:
        grid_res = TroposphericGRIDResolution[resolution.upper()]
    except KeyError as err:
        typer.echo("Wrong grid resolution. Check the --help section to see available resolutions")
        raise typer.Abort() from err

    typer.echo("Downloading VMF3 tropospheric products...")
    acq_date = PreciseDateTime.from_numeric_datetime(
        date.year,
        date.month,
        date.day,
        date.hour,
        date.minute,
        date.second,
    )

    outfiles = download_tropospheric_products(
        acq_date=acq_date,
        map_grid_resolution=grid_res,
        output_dir=output_directory,
    )
    typer.echo("Output files can be found here:")
    for file in outfiles:
        typer.echo(str(file))


class UtilitiesGroup(RichGroup):
    """Auxiliary command group rendering its commands in dedicated help panels."""

    def invoke(self, ctx: click.Context) -> Any:
        """Invoke the group, bridging typer's vendored click exceptions."""
        return invoke_with_typer_bridge(lambda: super(UtilitiesGroup, self).invoke(ctx))


def _commands_of(app: typer.Typer) -> dict[str, click.Command]:
    """Return the click commands registered in a staging typer app.

    Typer converts an app holding a single command into that command instead of a
    group, so both cases are handled.
    """
    converted = get_command(app)

    commands = getattr(converted, "commands", None)
    if commands is None:
        return {converted.name: converted}

    return dict(commands)


def _build_utilities_app() -> UtilitiesGroup:
    """Build the auxiliary command group with its help panels."""
    app = UtilitiesGroup(
        name="auxiliary",
        help="SCT Auxiliary CLI tools.",
        context_settings={"help_option_names": ["-h", "--help"]},
    )

    for panel_name, typer_app in (
        (CALIBRATION_SITES_PANEL, _calibration_sites_app),
        (ATMOSPHERIC_PRODUCTS_PANEL, _atmospheric_products_app),
    ):
        commands = _commands_of(typer_app)
        names = sorted(commands)

        for name in names:
            app.add_command(commands[name])

        app.add_panel(RichCommandPanel(panel_name, commands=names))

    return app


utilities_app = _build_utilities_app()
