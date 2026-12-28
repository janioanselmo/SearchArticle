"""The installed libraries accept the options the app uses. No network access."""

import ssl


def test_app_uses_the_system_certificates():
    import truststore

    import searchArticle  # noqa: F401

    assert ssl.SSLContext is truststore.SSLContext
