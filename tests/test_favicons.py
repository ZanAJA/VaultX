"""Tests for the favicon module's pure logic.

We don't test the network fetch here — that requires mocking and isn't
critical-path. We test the URL parsing, which is the security-relevant part.
"""

import pytest

from ui.favicons import extract_domain


class TestExtractDomain:
    """URL → domain extraction. Important because domain is sent to Google."""

    def test_full_url(self):
        assert extract_domain("https://github.com/user/repo") == "github.com"

    def test_http_url(self):
        assert extract_domain("http://example.com") == "example.com"

    def test_strips_www(self):
        assert extract_domain("https://www.google.com") == "google.com"

    def test_no_scheme_added_implicitly(self):
        assert extract_domain("github.com") == "github.com"

    def test_subdomain_kept(self):
        assert extract_domain("https://api.github.com/v3") == "api.github.com"

    def test_lowercased(self):
        assert extract_domain("https://GitHub.COM") == "github.com"

    def test_trims_whitespace(self):
        assert extract_domain("  https://github.com  ") == "github.com"

    def test_empty_returns_none(self):
        assert extract_domain("") is None
        assert extract_domain(None) is None

    def test_invalid_returns_none(self):
        assert extract_domain("not a url") is None
        assert extract_domain("just-some-text") is None
        assert extract_domain("://broken") is None

    def test_localhost_rejected(self):
        # No TLD → rejected by domain pattern
        assert extract_domain("http://localhost:8080") is None
