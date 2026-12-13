import pytest

from app.services.storage_service import set_storage, sniff_image_type
from app.tests.helpers import bearer, register_and_login

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 64


class FakeStorage:
    def __init__(self):
        self.uploads = []

    def upload(self, path, data, content_type):
        self.uploads.append((path, len(data), content_type))
        return f"https://project.supabase.co/storage/v1/object/public/vehicle-images/{path}"


@pytest.fixture
def storage():
    fake = FakeStorage()
    set_storage(fake)
    yield fake
    set_storage(None)


def test_magic_number_detection() -> None:
    assert sniff_image_type(PNG).content_type == "image/png"
    assert sniff_image_type(JPEG).content_type == "image/jpeg"
    assert sniff_image_type(WEBP).content_type == "image/webp"
    assert sniff_image_type(b"<svg xmlns=...") is None
    assert sniff_image_type(b"GIF89a") is None


def test_admin_can_upload_image(client, db_session, storage) -> None:
    token = register_and_login(client, db_session, email="img-admin@example.com", role="ADMIN")
    response = client.post(
        "/api/vehicles/images",
        headers=bearer(token),
        files={"file": ("../../etc/passwd.png", PNG, "image/png")},
    )
    assert response.status_code == 201
    url = response.json()["url"]
    assert url.startswith("https://") and url.endswith(".png")
    path, size, content_type = storage.uploads[0]
    assert path.startswith("vehicles/") and ".." not in path and "passwd" not in path
    assert content_type == "image/png" and size == len(PNG)


def test_client_content_type_is_not_trusted(client, db_session, storage) -> None:
    token = register_and_login(client, db_session, email="img-admin2@example.com", role="ADMIN")
    response = client.post(
        "/api/vehicles/images",
        headers=bearer(token),
        files={"file": ("evil.png", b"<html><script>alert(1)</script></html>", "image/png")},
    )
    assert response.status_code == 415
    assert storage.uploads == []


def test_oversized_image_rejected(client, db_session, storage, monkeypatch) -> None:
    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module.get_settings(), "max_image_bytes", 50)
    token = register_and_login(client, db_session, email="img-admin3@example.com", role="ADMIN")
    response = client.post("/api/vehicles/images", headers=bearer(token), files={"file": ("a.png", PNG, "image/png")})
    assert response.status_code == 413
    assert storage.uploads == []


def test_empty_upload_rejected(client, db_session, storage) -> None:
    token = register_and_login(client, db_session, email="img-admin4@example.com", role="ADMIN")
    response = client.post("/api/vehicles/images", headers=bearer(token), files={"file": ("a.png", b"", "image/png")})
    assert response.status_code == 400


def test_customers_cannot_upload(client, db_session, storage) -> None:
    token = register_and_login(client, db_session, email="img-user@example.com", role="USER")
    response = client.post("/api/vehicles/images", headers=bearer(token), files={"file": ("a.png", PNG, "image/png")})
    assert response.status_code == 403
    assert client.post("/api/vehicles/images", files={"file": ("a.png", PNG, "image/png")}).status_code == 401
    assert storage.uploads == []


def test_upload_unconfigured_returns_503(client, db_session) -> None:
    set_storage(None)
    token = register_and_login(client, db_session, email="img-admin5@example.com", role="ADMIN")
    response = client.post("/api/vehicles/images", headers=bearer(token), files={"file": ("a.png", PNG, "image/png")})
    assert response.status_code == 503
