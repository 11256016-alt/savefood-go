import pytest

import geocode


@pytest.fixture(autouse=True)
def no_geocoding_requests(monkeypatch):
    """Tests never reach the public geocoder; a test that needs results replaces _fetch itself."""
    def offline(params):
        raise geocode.GeocodeError("offline")
    monkeypatch.setattr(geocode, "_fetch", offline)
    geocode._cache.clear()
