---
icon: material/powershell
title: "CLI Utilities"
tags:
    - CLI
    - ionosphere
    - troposphere
    - rosamond
    - sarcalnet
    - download
---

# CLI Auxiliary Utilities

Auxiliary CLI utilities have been added to perform secondary tasks that can be useful to the user. The available
commands are listed in two sections, _Calibration Sites_ and _Atmospheric Products_, and can be accessed by calling:

```bash title="Auxiliary CLI Utilities"
sct auxiliary --help/-h
```

## Calibration Sites

Utilities dealing with calibration sites and their point targets.

### Convert Rosamond Point Target Dataset

This utility let the user convert a Rosamond Point Target dataset as downloaded from their site into a SCT compliant
Point Target .csv file.

```bash title="Rosamond Point Target Dataset Converter"
sct auxiliary rosamond-pt-converter -s <rosamond_dataset> -d <date> -out <output_dir>
```

### Query the SARCalNet Calibration Database

The SARCalNet calibration database can be queried directly from SCT. Access requires a client ID and client secret,
which can be supplied through the `SARCALNET_CLIENT_ID` and `SARCALNET_CLIENT_SECRET` environment variables or entered
interactively when prompted.

List all calibration sites grouped by country:

```bash title="SARCalNet Calibration Sites"
sct auxiliary sarcalnet sites
```

On wide terminals the list is rendered in two side-by-side blocks, split at the country boundary closest to half the
list. Use `--single-column/-sc` to force the vertical list layout.

Retrieve the latest survey for a calibration site and convert it to a SCT compliant Point Target .csv file:

```bash title="SARCalNet Site Survey"
sct auxiliary sarcalnet survey <site_id> [-d <reference_date>] [-out <output_dir>]
```

The site short ID is required, e.g. `AUSB` or `OKLA`. When the reference date is provided, the latest survey on or
before that date is selected; otherwise the latest available survey is used. The output file is named
`<site_name>_targets_<survey_date>.csv` and is saved in the output directory (`-out`), defaulting to the current
working directory.

SARCalNet can be slow or unreachable depending on the network path. Requests are bounded to 20 seconds and retried up
to 3 times on timeouts, connection failures, and transient server errors; when the service cannot be reached, the
command exits with an error message instead of hanging. If it fails consistently, check the network connection, VPN or
proxy settings.

### Convert SARCalNet Calibration Site Survey .json

This utility let the user convert a Calibration Site .json survey dataset downloaded from SARCalNet into a SCT compliant
Point Target .csv file.

```bash title="SARCalNet survey .json Converter"
sct auxiliary sarcalnet convert -s <survey.json> [-d <product_acq_date>] -out <output_dir>
```

The product acquisition date can be provided to select the closest survey available, otherwise the latest survey is
selected.

## Atmospheric Products

Utilities to download atmospheric delay products used to correct SAR acquisitions.

### Download of Ionospheric TEC Maps

This utility let the user download the Ionospheric TEC maps from the CDDIS repository using credentials.

```bash title="Ionospheric TEC Maps Downloader"
sct auxiliary iono-downloader -d "date" -c "analysis_center" -e "authentication_cddis_email" -out "output_dir"
```

### Download of Tropospheric VMF3 Products

This utility let the user download the Tropospheric VMF3 products from the VMF3 repository.

```bash title="Tropospheric VMF3 Products Downloader"
sct auxiliary tropo-downloader -d "date" -r "resolution" -out "output_dir"
```
