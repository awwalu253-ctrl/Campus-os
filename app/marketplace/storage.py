
"""Supabase Storage and image processing for Marketplace photos."""

import json
from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError


MAX_IMAGE_SIZE = 3 * 1024 * 1024
MAX_IMAGES = 3
MAX_IMAGE_PIXELS = 25_000_000
MAX_IMAGE_DIMENSION = 1200
TARGET_IMAGE_SIZE = 250 * 1024
MAX_PROCESSED_SIZE = 500 * 1024

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


class ImageValidationError(ValueError):
    """An uploaded image is invalid or exceeds an upload limit."""


class ImageStorageError(RuntimeError):
    """An image could not be stored or removed."""


def is_configured():
    config = current_app.config
    required = (
        "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY",
        "SUPABASE_STORAGE_BUCKET",
    )
    return all(str(config.get(key, "")).strip() for key in required)


def _storage_url(key=""):
    if not is_configured():
        raise ImageStorageError(
            "Marketplace photo storage is not configured yet."
        )

    config = current_app.config
    bucket = quote(config["SUPABASE_STORAGE_BUCKET"], safe="")
    base_url = config["SUPABASE_URL"].rstrip("/")

    path = f"/storage/v1/object/{bucket}"
    if key:
        path += f"/{quote(key, safe='/')}"

    return base_url + path


def _headers(content_type="application/octet-stream"):
    secret = current_app.config["SUPABASE_SERVICE_ROLE_KEY"]
    return {
        "apikey": secret,
        "Authorization": f"Bearer {secret}",
        "Content-Type": content_type,
    }


def _request(url, *, method, data=None, content_type="application/octet-stream"):
    headers = _headers(content_type)

    if method == "POST":
        headers["Cache-Control"] = "max-age=31536000"
        headers["x-upsert"] = "false"

    request = Request(
        url,
        data=data,
        headers=headers,
        method=method,
    )

    try:
        with urlopen(request, timeout=30) as response:
            return response.read()

    except HTTPError as exc:
        # Do not expose response bodies that could contain sensitive details.
        current_app.logger.error(
            "Supabase Storage request failed with HTTP status %s.",
            exc.code,
        )
        raise ImageStorageError(
            "We couldn't process your Marketplace photos. Please try again."
        ) from exc

    except (URLError, TimeoutError, OSError) as exc:
        current_app.logger.error("Supabase Storage connection failed.")
        raise ImageStorageError(
            "Marketplace photo storage is temporarily unavailable."
        ) from exc


def prepare_uploads(files):
    """Validate, resize and compress photos into WebP."""
    selected = [file for file in files if file and file.filename]

    if len(selected) > MAX_IMAGES:
        raise ImageValidationError(
            f"You can upload a maximum of {MAX_IMAGES} photos."
        )

    prepared = []

    for file in selected:
        raw = file.read()

        if not raw:
            raise ImageValidationError(
                "One of the selected photos is empty."
            )

        if len(raw) > MAX_IMAGE_SIZE:
            raise ImageValidationError(
                "Each photo must be 3 MB or smaller."
            )

        try:
            with Image.open(BytesIO(raw)) as original:
                image_format = original.format

                if image_format not in ALLOWED_FORMATS:
                    raise ImageValidationError(
                        "Only JPEG, PNG and WebP photos are supported."
                    )

                if original.width * original.height > MAX_IMAGE_PIXELS:
                    raise ImageValidationError(
                        "One of the photos has dimensions that are too large."
                    )

                original.verify()

            with Image.open(BytesIO(raw)) as original:
                image = ImageOps.exif_transpose(original)
                image.load()

                # Preserve transparency when present.
                has_alpha = (
                    "A" in image.getbands()
                    or "transparency" in image.info
                )

                if has_alpha:
                    image = image.convert("RGBA")
                else:
                    image = image.convert("RGB")

                image.thumbnail(
                    (MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION),
                    Image.Resampling.LANCZOS,
                )

                quality = 82
                output = BytesIO()

                while True:
                    output.seek(0)
                    output.truncate(0)

                    image.save(
                        output,
                        format="WEBP",
                        quality=quality,
                        method=6,
                    )

                    if (
                        output.tell() <= TARGET_IMAGE_SIZE
                        or quality <= 60
                    ):
                        break

                    quality -= 5

                data = output.getvalue()

                if len(data) > MAX_PROCESSED_SIZE:
                    raise ImageValidationError(
                        "This photo is too complex to compress sufficiently. "
                        "Please choose another photo."
                    )

                prepared.append({
                    "data": data,
                    "extension": "webp",
                    "content_type": "image/webp",
                })

        except ImageValidationError:
            raise
        except (
            UnidentifiedImageError,
            OSError,
            Image.DecompressionBombError,
        ) as exc:
            raise ImageValidationError(
                "One of the uploaded files is not a valid image."
            ) from exc

    return prepared


def upload_images(images, *, university_id, product_id):
    """Upload processed photos and return their Supabase object keys."""
    if not images:
        return []

    uploaded_keys = []

    try:
        for image in images:
            key = (
                f"marketplace/{university_id}/{product_id}/"
                f"{uuid4().hex}.webp"
            )

            _request(
                _storage_url(key),
                method="POST",
                data=image["data"],
                content_type=image["content_type"],
            )

            uploaded_keys.append(key)

    except Exception as exc:
        cleanup_succeeded = delete_images(uploaded_keys)

        if uploaded_keys and not cleanup_succeeded:
            current_app.logger.error(
                "Failed upload left %s Marketplace object(s) requiring cleanup.",
                len(uploaded_keys),
            )

        if isinstance(exc, ImageStorageError):
            raise

        raise ImageStorageError(
            "We couldn't upload your photos. Please try again."
        ) from exc

    return uploaded_keys

def upload_business_logo(image, *, university_id, business_id):
    """Upload one processed business logo and return its object key."""
    if not image:
        raise ImageValidationError("Choose a logo to upload.")

    key = (
        f"marketplace/businesses/{university_id}/{business_id}/"
        f"{uuid4().hex}.webp"
    )

    try:
        _request(
            _storage_url(key),
            method="POST",
            data=image["data"],
            content_type=image["content_type"],
        )
    except ImageStorageError:
        raise
    except Exception as exc:
        raise ImageStorageError(
            "We couldn't upload your business logo. Please try again."
        ) from exc

    return key
    
def delete_images(keys):
    """Delete stored Marketplace photos.

    Returns True when deletion succeeds, False when cleanup fails.
    Cleanup failures are logged but never interrupt the caller.
    """
    keys = list(dict.fromkeys(key for key in keys if key))

    if not keys:
        return True

    try:
        payload = json.dumps({"prefixes": keys}).encode("utf-8")

        _request(
            _storage_url(),
            method="DELETE",
            data=payload,
            content_type="application/json",
        )

        return True

    except Exception:
        current_app.logger.exception(
            "Marketplace photo cleanup failed for %s object(s).",
            len(keys),
        )
        return False


def public_url(key):
    """Return a public URL for a Marketplace photo."""
    if not key or not is_configured():
        return ""

    config = current_app.config
    bucket = quote(config["SUPABASE_STORAGE_BUCKET"], safe="")
    encoded_key = quote(key, safe="/")

    return (
        f"{config['SUPABASE_URL'].rstrip('/')}"
        f"/storage/v1/object/public/{bucket}/{encoded_key}"
    )
