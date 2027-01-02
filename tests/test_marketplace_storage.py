
import json
import logging

import pytest

from app.marketplace import storage
from app.marketplace.storage import ImageStorageError


def _configure_storage(app):
    app.config.update(
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_SERVICE_ROLE_KEY="test-service-role-key",
        SUPABASE_STORAGE_BUCKET="marketplace-images",
    )


def test_delete_images_returns_true_on_success(app, monkeypatch):
    with app.app_context():
        _configure_storage(app)
        captured = {}

        def fake_request(url, *, method, data=None, content_type=None):
            captured["url"] = url
            captured["method"] = method
            captured["payload"] = json.loads(data)
            captured["content_type"] = content_type

        monkeypatch.setattr(storage, "_request", fake_request)

        result = storage.delete_images([
            "marketplace/1/10/photo-one.webp",
            "marketplace/1/10/photo-two.webp",
        ])

        assert result is True
        assert captured["method"] == "DELETE"
        assert captured["payload"]["prefixes"] == [
            "marketplace/1/10/photo-one.webp",
            "marketplace/1/10/photo-two.webp",
        ]
        assert captured["content_type"] == "application/json"


def test_delete_images_returns_false_on_failure(app, monkeypatch, caplog):
    with app.app_context():
        _configure_storage(app)

        def fake_request(*args, **kwargs):
            raise ImageStorageError("Storage unavailable.")

        monkeypatch.setattr(storage, "_request", fake_request)

        with caplog.at_level(logging.ERROR):
            result = storage.delete_images([
                "marketplace/1/10/photo-one.webp",
            ])

        assert result is False
        assert "Marketplace photo cleanup failed" in caplog.text


def test_upload_images_cleans_up_previous_uploads_on_failure(
    app, monkeypatch
):
    with app.app_context():
        _configure_storage(app)

        calls = []
        uploaded_key = None

        def fake_request(url, *, method, data=None, content_type=None):
            nonlocal uploaded_key

            if method == "POST":
                calls.append("POST")

                if len(calls) == 1:
                    uploaded_key = url.split(
                        "/storage/v1/object/marketplace-images/",
                        1,
                    )[1]
                    return b"{}"

                raise ImageStorageError("Second upload failed.")

            if method == "DELETE":
                calls.append("DELETE")
                payload = json.loads(data)

                assert payload["prefixes"] == [uploaded_key]
                return b"{}"

            raise AssertionError(f"Unexpected method: {method}")

        monkeypatch.setattr(storage, "_request", fake_request)

        images = [
            {"data": b"first-image", "content_type": "image/webp"},
            {"data": b"second-image", "content_type": "image/webp"},
        ]

        with pytest.raises(
            ImageStorageError,
            match="Second upload failed",
        ):
            storage.upload_images(
                images,
                university_id=1,
                product_id=10,
            )

        assert calls == ["POST", "POST", "DELETE"]
        assert uploaded_key is not None
