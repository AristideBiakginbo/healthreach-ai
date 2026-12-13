"""geoBoundaries administrative boundary adapter."""

import hashlib
import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

import pycountry

GEBOUNDARIES_API = "https://www.geoboundaries.org/api/current"


def build_geoboundaries_url(country_code: str, administrative_level: int) -> str:
    """Build the documented geoBoundaries metadata URL."""

    country = pycountry.countries.get(alpha_2=country_code.upper())
    if country is None:
        raise ValueError("country_code must be an assigned ISO 3166-1 alpha-2 code")
    if administrative_level < 0:
        raise ValueError("admin_level must be nonnegative")
    return (
        f"{GEBOUNDARIES_API}/gbOpen/{quote(country.alpha_3)}/"
        f"ADM{administrative_level}/"
    )


def fetch_geoboundaries(
    country_code: str,
    admin_level: int,
    destination: str | Path,
    timeout_seconds: float = 20,
    retries: int = 2,
) -> tuple[dict[str, object], Path]:
    """Fetch the documented geoBoundaries current release for one country."""

    code = country_code.upper()
    if len(code) != 2 or not code.isalpha():
        raise ValueError("country_code must be an ISO 3166-1 alpha-2 code")
    country = pycountry.countries.get(alpha_2=code)
    if country is None:
        raise ValueError("country_code must be an assigned ISO 3166-1 alpha-2 code")
    if admin_level < 0:
        raise ValueError("admin_level must be nonnegative")

    metadata_url = build_geoboundaries_url(code, admin_level)
    request = Request(metadata_url, headers={"User-Agent": "HealthReach-AI/0.1"})
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            if response.status != 200:
                raise RuntimeError(
                    f"geoBoundaries metadata returned HTTP {response.status}"
                )
            metadata = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise RuntimeError(
            f"geoBoundaries metadata request failed: HTTP {error.code}"
        ) from error
    except URLError as error:
        if retries > 0:
            time.sleep(1)
            return fetch_geoboundaries(
                country_code,
                admin_level,
                destination,
                timeout_seconds,
                retries - 1,
            )
        raise RuntimeError("geoBoundaries metadata request failed") from error

    download_url = metadata.get("gjDownloadURL") or metadata.get("gjDownloadUrl")
    if not isinstance(download_url, str):
        raise RuntimeError("geoBoundaries response did not provide a GeoJSON download URL")
    output = Path(destination)
    output.parent.mkdir(parents=True, exist_ok=True)
    download_request = Request(download_url, headers={"User-Agent": "HealthReach-AI/0.1"})
    with urlopen(download_request, timeout=timeout_seconds) as response:
        content_type = response.headers.get("Content-Type", "")
        if "json" not in content_type.lower() and "geojson" not in content_type.lower():
            raise RuntimeError(
                f"geoBoundaries download returned unexpected content type: {content_type}"
            )
        payload = response.read()
        parsed = json.loads(payload.decode("utf-8"))
        if parsed.get("type") not in {"FeatureCollection", "Feature"}:
            raise RuntimeError("geoBoundaries download is not valid GeoJSON")
    temporary = output.with_suffix(output.suffix + ".part")
    temporary.write_bytes(payload)
    temporary.replace(output)
    metadata["download_checksum"] = f"sha256:{hashlib.sha256(payload).hexdigest()}"
    return metadata, output
