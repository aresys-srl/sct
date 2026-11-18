import pandas as pd
from xcube_geodb.core.geodb import GeoDBClient


def get_site(site_id: str, cal_sites: pd.DataFrame) -> pd.Series:
    matches = cal_sites[
        cal_sites["short_site_id"].str.upper() == site_id.upper()
    ]

    if matches.empty:
        raise ValueError(f"Unknown calibration site: {site_id}")

    return matches.iloc[0]

def get_site_targets(site_id: str, cal_targets: pd.DataFrame) -> pd.DataFrame:
    return cal_targets[
        cal_targets["short_site_id"].str.upper() == site_id.upper()
    ]

def get_site_surveys(site_id: str, cal_surveys: pd.DataFrame) -> pd.DataFrame:
    targets = get_site_targets(site_id)

    target_ids = targets["target_id"].dropna().tolist()

    return cal_surveys[
        cal_surveys["target_id"].isin(target_ids)
    ]

def filter_surveys(cal_surveys: pd.DataFrame, date: Datetime | None = None) -> pd.Series | None:

    if cal_surveys.empty:
        return None

    surveys = cal_surveys.copy()
    surveys["survey_date"] = pd.to_datetime(surveys["survey_date"])

    if date is not None:
        surveys = surveys[
            surveys["survey_date"] <= pd.Timestamp(date)
        ]

        if surveys.empty:
            return None

    return surveys.sort_values("survey_date").iloc[-1]

if __name__ == "__main__":
    from xcube_geodb.core.geodb import GeoDBClient

    geoDB = GeoDBClient(
    client_id="e2ff7ff74bae4f519412795e6b64f465",
    client_secret="48715e30953940adac1331bf215dceb9",
    server_url="https://xcube-geodb.brockmann-consult.de",
    auth_domain="https://winchester.production.brockmann-consult.de/winchester"
    )

    cal_sites = geoDB.get_collection(
        "calibration_sites",
        database="sarcalnet"
    )


print(
    cal_sites[
        [
            "short_site_id",
            "site_name",
            "country",
        ]
    ].sort_values("site_name")
)

df = geoDB.get_collection_pg("calibration_sites", where="sitename = 'surat_basin'", database="sarcalnet")
...