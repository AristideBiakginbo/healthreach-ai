"""Explicit WHO GHO OData adapter for the TB incidence-rate indicator."""

import json
import math
from datetime import UTC, date, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import pycountry
from pydantic import ValidationError

from app.health_burden.catalog import (
    WHO_TB_CONDITION_ID,
    WHO_TB_INCIDENCE_INDICATOR_CODE,
    WHO_TB_INCIDENCE_INDICATOR_ID,
    WHO_TB_SOURCE_DATASET_ID,
    get_indicator,
)
from app.health_burden.schemas import (
    GeographicUnit,
    GeographyType,
    HealthObservation,
    ObservationStatus,
    ReportingPeriod,
    UncertaintyInterval,
    ValidationStatus,
)

WHO_GHO_API = "https://ghoapi.azureedge.net/api"
WHO_GHO_HOST = "ghoapi.azureedge.net"
MAX_RESPONSE_BYTES = 2_000_000
WHO_TB_UNCERTAINTY_MEANING = (
    "WHO 95% uncertainty interval; GHO Low and High fields. "
    "The WHO Global Tuberculosis Report describes Low and High as the "
    "5th and 95th percentiles."
)


class WHOProviderError(RuntimeError):
    """A failed or malformed WHO GHO response."""


def build_who_gho_url(country_iso3: str) -> str:
    """Build a bounded country-only query for the configured WHO indicator."""

    code = country_iso3.strip().upper()
    if pycountry.countries.get(alpha_3=code) is None:
        raise ValueError("country_iso3 must be an assigned ISO 3166-1 alpha-3 code")
    query = urlencode({"$filter": f"SpatialDim eq '{code}'", "$orderby": "TimeDim"})
    return f"{WHO_GHO_API}/{WHO_TB_INCIDENCE_INDICATOR_CODE}?{query}"


def _read_json(url: str, timeout_seconds: float) -> dict[str, object]:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "HealthReach-AI/0.1",
        },
    )
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            if response.status != 200:
                raise WHOProviderError(f"WHO GHO API returned HTTP {response.status}")
            content_type = response.headers.get("Content-Type", "")
            if content_type and "json" not in content_type.casefold():
                raise WHOProviderError("WHO GHO API returned a non-JSON content type")
            payload = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as error:
        raise WHOProviderError(f"WHO GHO API returned HTTP {error.code}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise WHOProviderError("WHO GHO API request failed or timed out") from error

    if len(payload) > MAX_RESPONSE_BYTES:
        raise WHOProviderError("WHO GHO response exceeded the configured size limit")
    try:
        decoded = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise WHOProviderError("WHO GHO API returned malformed JSON") from error
    if not isinstance(decoded, dict):
        raise WHOProviderError("WHO GHO response must be a JSON object")
    return decoded


def _validate_next_url(url: str) -> str:
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.netloc != WHO_GHO_HOST
        or parts.path != f"/api/{WHO_TB_INCIDENCE_INDICATOR_CODE}"
    ):
        raise WHOProviderError("WHO GHO response contained an unexpected pagination URL")
    return url


def _fetch_pages(country_iso3: str, timeout_seconds: float) -> list[dict[str, object]]:
    url: str | None = build_who_gho_url(country_iso3)
    records: list[dict[str, object]] = []
    seen_urls: set[str] = set()
    while url is not None:
        if url in seen_urls:
            raise WHOProviderError("WHO GHO pagination repeated a page URL")
        seen_urls.add(url)
        payload = _read_json(url, timeout_seconds)
        values = payload.get("value")
        if not isinstance(values, list) or any(not isinstance(item, dict) for item in values):
            raise WHOProviderError("WHO GHO response value must be a list of records")
        records.extend(values)
        next_link = payload.get("@odata.nextLink")
        if next_link is not None and not isinstance(next_link, str):
            raise WHOProviderError("WHO GHO nextLink must be a URL string")
        url = _validate_next_url(next_link) if isinstance(next_link, str) else None
    return records


def _numeric_value(row: dict[str, object], key: str) -> float | None:
    value = row.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WHOProviderError(f"WHO GHO field {key} must be a number or null")
    result = float(value)
    if not math.isfinite(result):
        raise WHOProviderError(f"WHO GHO field {key} must be finite")
    return result


def _record_datetime(row: dict[str, object], key: str) -> datetime | None:
    value = row.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise WHOProviderError(f"WHO GHO field {key} must be a timestamp or null")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise WHOProviderError(f"WHO GHO field {key} is not a valid timestamp") from error
    if parsed.tzinfo is None:
        raise WHOProviderError(f"WHO GHO field {key} must include a timezone")
    return parsed


def parse_who_gho_records(
    records: list[dict[str, object]],
    country_iso3: str,
    extracted_at: datetime | None = None,
) -> tuple[HealthObservation, ...]:
    """Parse source rows without filling missing periods or changing their values."""

    code = country_iso3.strip().upper()
    country = pycountry.countries.get(alpha_3=code)
    if country is None:
        raise ValueError("country_iso3 must be an assigned ISO 3166-1 alpha-3 code")
    indicator = get_indicator(WHO_TB_INCIDENCE_INDICATOR_ID)
    if indicator is None:
        raise WHOProviderError("WHO TB incidence indicator is absent from the local catalog")
    extraction_time = extracted_at or datetime.now(UTC)
    if extraction_time.tzinfo is None:
        raise ValueError("extracted_at must include a timezone")

    observations: list[HealthObservation] = []
    seen: set[tuple[str, int]] = set()
    for row in records:
        if row.get("IndicatorCode") != WHO_TB_INCIDENCE_INDICATOR_CODE:
            raise WHOProviderError("WHO GHO record contains an unexpected indicator code")
        if row.get("SpatialDimType") != "COUNTRY":
            raise WHOProviderError("WHO GHO TB incidence records must use country-level geography")
        if row.get("SpatialDim") != code:
            raise WHOProviderError("WHO GHO returned a geography outside the requested country")
        if row.get("TimeDimType") != "YEAR":
            raise WHOProviderError("WHO GHO TB incidence records must use annual periods")
        if any(row.get(name) is not None for name in ("Dim1", "Dim2", "Dim3")):
            raise WHOProviderError("WHO GHO returned unsupported stratified TB incidence records")

        year_value = row.get("TimeDim")
        if isinstance(year_value, bool) or not isinstance(year_value, int):
            raise WHOProviderError("WHO GHO TimeDim must be an integer year")
        try:
            period = ReportingPeriod(
                start_date=date(year_value, 1, 1),
                end_date=date(year_value, 12, 31),
                period_type="calendar_year",
                label=str(year_value),
            )
        except ValueError as error:
            raise WHOProviderError("WHO GHO TimeDim is outside the supported calendar") from error

        original_value = row.get("Value")
        if original_value is not None and not isinstance(original_value, str):
            raise WHOProviderError("WHO GHO Value must be a display string or null")
        numeric = _numeric_value(row, "NumericValue")
        lower = _numeric_value(row, "Low")
        upper = _numeric_value(row, "High")
        if (lower is None) != (upper is None):
            raise WHOProviderError("WHO GHO uncertainty bounds must both be present or both null")
        if numeric is None and (original_value is not None or lower is not None):
            raise WHOProviderError("WHO GHO numeric value is missing from a populated record")
        if numeric is not None and not isinstance(original_value, str):
            raise WHOProviderError("WHO GHO display value is missing from a populated record")

        source_updated_at = _record_datetime(row, "Date")
        source_vintage = row.get("Date")
        if source_vintage is not None and not isinstance(source_vintage, str):
            raise WHOProviderError("WHO GHO Date must be a timestamp string or null")
        identity = (code, year_value)
        if identity in seen:
            raise WHOProviderError("WHO GHO response contains duplicate country-year records")
        seen.add(identity)

        uncertainty = None
        if lower is not None and upper is not None:
            try:
                uncertainty = UncertaintyInterval(
                    lower=lower,
                    upper=upper,
                    meaning=WHO_TB_UNCERTAINTY_MEANING,
                    lower_percentile=5,
                    upper_percentile=95,
                )
            except ValidationError as error:
                raise WHOProviderError(
                    "WHO GHO uncertainty bounds are invalid"
                ) from error
        status = (
            ObservationStatus.AVAILABLE
            if numeric is not None
            else ObservationStatus.MISSING
        )
        source_record_id = row.get("Id")
        if source_record_id is not None and not isinstance(source_record_id, (str, int)):
            raise WHOProviderError("WHO GHO Id must be a string, integer, or null")

        try:
            observation = HealthObservation(
                observation_id=(
                    f"{WHO_TB_INCIDENCE_INDICATOR_ID}:{code}:{year_value}:"
                    f"{source_vintage or 'unknown'}"
                ),
                indicator_id=indicator.indicator_id,
                condition_id=WHO_TB_CONDITION_ID,
                geographic_unit=GeographicUnit(
                    geographic_unit_id=f"who-gho:country:{code}",
                    name=country.name,
                    geography_type=GeographyType.COUNTRY,
                    country_iso2=country.alpha_2,
                    country_iso3=country.alpha_3,
                    source_geography_code=code,
                    source_geography_code_system="WHO GHO SpatialDim",
                    source_geography_level="COUNTRY",
                ),
                period=period,
                value=numeric,
                unit=indicator.unit,
                numerator_semantics=indicator.numerator_semantics,
                denominator_semantics=indicator.denominator_semantics,
                statistic_classification=indicator.statistic_classification,
                source_dataset_id=WHO_TB_SOURCE_DATASET_ID,
                source_record_id=str(source_record_id) if source_record_id is not None else None,
                source_vintage=source_vintage,
                source_record_updated_at=source_updated_at,
                source_published_at=None,
                extracted_at=extraction_time,
                original_value=original_value,
                uncertainty=uncertainty if numeric is not None else None,
                status=status,
                validation_status=ValidationStatus.VALID,
                limitations=indicator.limitations,
            )
        except ValidationError as error:
            raise WHOProviderError("WHO GHO record violates the observation schema") from error
        observations.append(observation)
    return tuple(sorted(observations, key=lambda item: item.period.start_date))


def fetch_who_gho_tb_incidence(
    country_iso3: str,
    timeout_seconds: float = 20,
    extracted_at: datetime | None = None,
) -> tuple[HealthObservation, ...]:
    """Fetch WHO annual TB incidence-rate records for one ISO 3166-1 country."""

    if timeout_seconds <= 0 or not math.isfinite(timeout_seconds):
        raise ValueError("timeout_seconds must be finite and positive")
    records = _fetch_pages(country_iso3, timeout_seconds)
    return parse_who_gho_records(records, country_iso3, extracted_at)
