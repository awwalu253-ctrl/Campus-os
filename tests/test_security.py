
def test_security_headers_present(client):
    response = client.get("/healthz")
    headers = response.headers

    assert headers.get("X-Content-Type-Options") == "nosniff"
    assert headers.get("X-Frame-Options") == "DENY"
    assert "strict-origin-when-cross-origin" in headers.get(
        "Referrer-Policy", ""
    )
    assert "geolocation=(self)" in headers.get("Permissions-Policy", "")
    assert "Content-Security-Policy" in headers


def test_csp_does_not_allow_mapbox(client):
    response = client.get("/healthz")
    csp = response.headers.get("Content-Security-Policy", "")

    assert "mapbox" not in csp.lower()
    assert "blob:" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp


def test_csp_allows_google_fonts(client):
    response = client.get("/healthz")
    csp = response.headers.get("Content-Security-Policy", "")

    assert "https://fonts.googleapis.com" in csp
    assert "https://fonts.gstatic.com" in csp


def test_csp_allows_supabase_images(client):
    response = client.get("/healthz")
    csp = response.headers.get("Content-Security-Policy", "")

    assert "https://pvkshjgkauzrjtbpizfo.supabase.co" in csp
