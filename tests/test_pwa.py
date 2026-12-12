def test_manifest_is_served_with_installable_app_metadata(client):
    response = client.get("/manifest.webmanifest")

    assert response.status_code == 200
    assert response.mimetype == "application/manifest+json"
    manifest = response.get_json()
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/"
    assert any(icon["sizes"] == "512x512" for icon in manifest["icons"])


def test_manifest_json_is_served_for_android_install(client):
    response = client.get("/manifest.json")

    assert response.status_code == 200
    assert response.mimetype == "application/manifest+json"
    manifest = response.get_json()
    assert manifest["name"] == "Finora"
    assert manifest["short_name"] == "Finora"
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert {icon["sizes"] for icon in manifest["icons"]} >= {"192x192", "512x512"}


def test_service_worker_has_root_scope_and_does_not_cache_api(client):
    response = client.get("/service-worker.js")

    assert response.status_code == 200
    assert response.mimetype == "application/javascript"
    assert response.headers["Service-Worker-Allowed"] == "/"
    assert b'url.pathname.startsWith("/api/")' in response.data
    assert b"caches.match" in response.data


def test_homepage_links_to_pwa_manifest_and_ios_icon(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b'href="/manifest.json"' in response.data
    assert b"apple-touch-icon.png" in response.data
    assert b"viewport-fit=cover" in response.data
