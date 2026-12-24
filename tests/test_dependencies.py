"""The installed libraries accept the options the app uses. No network access."""

from habanero import Crossref


def test_crossref_accepts_timeout():
    # habanero 1.x has no `timeout`: every Crossref search failed
    Crossref(timeout=60, mailto="")
