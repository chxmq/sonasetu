"""One small HTTPS helper for WhatsApp, Sarvam and Lyzr. Tests replace request() to fake those services."""
import http.client
import json
import urllib.error
import urllib.request
import uuid


class Failed(Exception):
    """A call to an outside service failed. status is 0 when no HTTP response came back."""

    def __init__(self, status: int, detail: str):
        super().__init__(f"HTTP {status}: {detail}" if status else detail)
        self.status, self.detail = status, detail
        self.transient = status == 0 or status == 429 or status >= 500  # worth trying again later


def request(method: str, url: str, *, headers: dict | None = None, json_body=None, data: bytes | None = None,
            timeout: float = 10) -> bytes:
    headers = dict(headers or {})
    if json_body is not None:
        data = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method=method),
                                    timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as e:
        raise Failed(e.code, e.read()[:500].decode(errors="replace")) from None
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as e:
        raise Failed(0, f"{type(e).__name__}: {e}") from None


def multipart(fields: dict[str, str], file_field: str, filename: str, content: bytes, mime: str) -> tuple[bytes, str]:
    """A multipart/form-data body and its Content-Type header."""
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in fields.items()]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
                 f'Content-Type: {mime}\r\n\r\n'.encode() + content + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"
