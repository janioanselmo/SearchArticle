"""The installed libraries accept the options the app uses. No network access."""

import ssl

from habanero import Crossref


def test_crossref_accepts_timeout():
    # habanero 1.x has no `timeout`: every Crossref search failed
    Crossref(timeout=60, mailto="")


def test_app_uses_the_system_certificates():
    import truststore

    import searchArticle  # noqa: F401

    assert ssl.SSLContext is truststore.SSLContext
