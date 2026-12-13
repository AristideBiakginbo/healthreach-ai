"""Tests for globally portable study area configuration."""

import pytest
from pydantic import ValidationError

from app.domain.study_area import DataAvailability, GeographicBounds, StudyArea


def test_study_area_defaults_to_not_assessed_and_normalizes_codes() -> None:
    study_area = StudyArea(
        study_area_id="regional-pilot",
        country_name="Japan",
        iso_country_code="jp",
        timezone="Asia/Tokyo",
        currency="jpy",
        accessibility_thresholds_minutes=(15, 30),
    )

    assert study_area.iso_country_code == "JP"
    assert study_area.currency == "JPY"
    assert study_area.data_availability is DataAvailability.NOT_ASSESSED


def test_study_area_rejects_malformed_country_codes() -> None:
    with pytest.raises(ValidationError):
        StudyArea(
            study_area_id="example",
            country_name="Example",
            iso_country_code="JPN",
        )


def test_study_area_rejects_non_positive_accessibility_thresholds() -> None:
    with pytest.raises(ValidationError):
        StudyArea(
            study_area_id="example",
            country_name="Example",
            iso_country_code="JP",
            accessibility_thresholds_minutes=(0,),
        )


def test_geographic_bounds_accept_dateline_crossing() -> None:
    bounds = GeographicBounds(west=170, south=-10, east=-170, north=10)

    assert bounds.west > bounds.east


def test_geographic_bounds_reject_inverted_latitude_range() -> None:
    with pytest.raises(ValidationError):
        GeographicBounds(west=-10, south=20, east=10, north=10)
