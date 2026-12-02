"""Tempat menyimpan berkas asli dokumen.

- Lokal (pengembangan, UAT di laptop): berkas di folder SOURCE_STORAGE_PATH;
  file_path di database berisi path absolut seperti sebelumnya.
- Supabase Storage (deploy): berkas di bucket privat; file_path berisi
  "supabase://<bucket>/<key>". Server tanpa disk permanen (Vercel) mengunduh
  berkas ke folder sementara saat perlu membacanya.

Pilihan ditentukan oleh SUPABASE_URL dan SUPABASE_SERVICE_KEY: jika keduanya
terisi, Supabase dipakai.
"""

import hashlib
import tempfile
from pathlib import Path
from urllib.parse import quote

from app.core.config import settings
from app.core.exceptions import BusinessRuleError, ResourceNotFoundError

REMOTE_PREFIX = "supabase://"
_CACHE_DIR = Path(tempfile.gettempdir()) / "dca-sources"


def clean_url(url: str) -> str:
    """Spasi/kutip tersalin dibuang; https:// ditambahkan jika tidak ada."""
    url = (url or "").strip().strip("'\"").strip().rstrip("/")
    if url and not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def is_remote(stored_path: str) -> bool:
    return (stored_path or "").startswith(REMOTE_PREFIX)


class LocalFileStore:
    remote = False

    def __init__(self, root: str | Path | None = None):
        self.root = Path(root or settings.source_storage_path).resolve()

    def save(self, key: str, data: bytes, content_type: str | None = None) -> str:
        target = (self.root / key).resolve()
        # Tujuan wajib tetap di dalam folder penyimpanan.
        if self.root not in target.parents:
            raise BusinessRuleError("Nama berkas tidak valid.")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(data)
        return str(target)

    def exists(self, stored_path: str) -> bool:
        return Path(stored_path).is_file()

    def local_path(self, stored_path: str) -> Path:
        path = Path(stored_path)
        if not path.is_file():
            raise ResourceNotFoundError("Berkas asli tidak tersedia di penyimpanan.")
        return path

    def size(self, stored_path: str) -> int | None:
        path = Path(stored_path)
        return path.stat().st_size if path.is_file() else None

    def delete(self, stored_path: str) -> bool:
        path = Path(stored_path)
        if not path.is_absolute():
            path = Path.cwd() / path
        path = path.resolve()
        if self.root not in path.parents:
            return False
        path.unlink(missing_ok=True)
        parent = path.parent
        if parent != self.root and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
        return True


class SupabaseFileStore:
    remote = True

    def __init__(self, url: str | None = None, key: str | None = None, bucket: str | None = None, client=None):
        self.url = clean_url(url or settings.supabase_url)
        self.key = (key or settings.supabase_service_key).strip().strip("'\"").strip()
        self.bucket = bucket or settings.supabase_bucket
        if client is None:
            import httpx

            client = httpx.Client(timeout=120)
        self.client = client

    # ---------- helpers ----------

    @property
    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.key}", "apikey": self.key}

    def _object_url(self, key: str) -> str:
        return f"{self.url}/storage/v1/object/{self.bucket}/{quote(key)}"

    def stored_path(self, key: str) -> str:
        return f"{REMOTE_PREFIX}{self.bucket}/{key}"

    def key_of(self, stored_path: str) -> str:
        if not is_remote(stored_path):
            raise BusinessRuleError("Berkas tidak tersimpan di Supabase Storage.")
        bucket, _, key = stored_path[len(REMOTE_PREFIX):].partition("/")
        if bucket != self.bucket or not key:
            raise BusinessRuleError("Lokasi berkas tidak dikenali.")
        return key

    @staticmethod
    def _check(response, action: str):
        if response.status_code >= 400:
            raise BusinessRuleError(f"Penyimpanan berkas gagal ({action}, HTTP {response.status_code}).")
        return response

    # ---------- operasi ----------

    def save(self, key: str, data: bytes, content_type: str | None = None) -> str:
        headers = {**self._headers, "Content-Type": content_type or "application/octet-stream", "x-upsert": "true"}
        self._check(self.client.post(self._object_url(key), content=data, headers=headers), "unggah")
        return self.stored_path(key)

    def read_bytes(self, stored_path: str) -> bytes:
        response = self.client.get(self._object_url(self.key_of(stored_path)), headers=self._headers)
        if response.status_code in (400, 404):
            raise ResourceNotFoundError("Berkas asli tidak tersedia di penyimpanan.")
        return self._check(response, "unduh").content

    def exists(self, stored_path: str) -> bool:
        try:
            key = self.key_of(stored_path)
        except BusinessRuleError:
            return False
        response = self.client.head(self._object_url(key), headers=self._headers)
        return response.status_code == 200

    def local_path(self, stored_path: str) -> Path:
        """Mengunduh ke folder sementara (sekali per proses) dan mengembalikan path-nya."""
        key = self.key_of(stored_path)
        digest = hashlib.sha256(key.encode()).hexdigest()[:16]
        target = _CACHE_DIR / digest / Path(key).name
        if not target.is_file():
            data = self.read_bytes(stored_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return target

    def size(self, stored_path: str) -> int | None:
        return None

    def delete(self, stored_path: str) -> bool:
        key = self.key_of(stored_path)
        response = self.client.request(
            "DELETE", f"{self.url}/storage/v1/object/{self.bucket}",
            json={"prefixes": [key]}, headers=self._headers,
        )
        self._check(response, "hapus")
        return True

    def move(self, source_key: str, destination_key: str) -> str:
        response = self.client.post(
            f"{self.url}/storage/v1/object/move",
            json={"bucketId": self.bucket, "sourceKey": source_key, "destinationKey": destination_key},
            headers=self._headers,
        )
        if response.status_code >= 400:
            # Tujuan sudah ada (berkas identik di dokumen lain/salinan): cukup hapus sumbernya.
            self.client.request("DELETE", f"{self.url}/storage/v1/object/{self.bucket}",
                                json={"prefixes": [source_key]}, headers=self._headers)
        return self.stored_path(destination_key)

    def signed_url(self, stored_path: str, filename: str | None = None, download: bool = False,
                   expires_in: int = 600) -> str:
        key = self.key_of(stored_path)
        response = self._check(self.client.post(
            f"{self.url}/storage/v1/object/sign/{self.bucket}/{quote(key)}",
            json={"expiresIn": expires_in}, headers=self._headers,
        ), "tautan")
        signed = response.json().get("signedURL") or response.json().get("signedUrl")
        url = f"{self.url}/storage/v1{signed}"
        if download:
            url += f"&download={quote(filename or Path(key).name)}"
        return url

    def signed_upload_url(self, key: str) -> str:
        response = self._check(self.client.post(
            f"{self.url}/storage/v1/object/upload/sign/{self.bucket}/{quote(key)}",
            headers=self._headers,
        ), "tautan unggah")
        return f"{self.url}/storage/v1{response.json()['url']}"


_store = None


def get_file_store():
    global _store
    if _store is None:
        if settings.supabase_url and settings.supabase_service_key:
            _store = SupabaseFileStore()
        else:
            _store = LocalFileStore()
    return _store


def store_for(stored_path: str):
    """Penyimpanan yang cocok untuk satu file_path (data lama tetap lokal)."""
    if is_remote(stored_path):
        store = get_file_store()
        if not store.remote:
            raise ResourceNotFoundError("Berkas tersimpan di Supabase, tetapi Supabase belum dikonfigurasi.")
        return store
    return LocalFileStore()
