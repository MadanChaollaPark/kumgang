"""Validate and carry a local image through K25 message review."""

from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from dataclasses import dataclass
from hashlib import sha256
import re
from zlib import crc32

from .. import services as svc

MAX_IMAGE_BYTES = 512 * 1024
MAX_ENCODED_LENGTH = (MAX_IMAGE_BYTES + 2) // 3 * 4
PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
PNG_END = b"\x00\x00\x00\x00IEND\xae\x42\x60\x82"


@dataclass(frozen=True)
class Image:
    name: str
    mime: str
    data: bytes

    def encoded(self):
        return b64encode(self.data).decode("ascii")

    def review_details(self):
        return {
            "name": self.name, "mime": self.mime, "size": len(self.data),
            "sha256": sha256(self.data).hexdigest(),
        }


def jpeg_size(data):
    if not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
        return None
    pos = 2
    size = None
    while pos + 4 < len(data) and data[pos] == 0xFF:
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos + 3 > len(data):
            return None
        marker = data[pos]
        if marker == 0xD9:
            return None
        length = int.from_bytes(data[pos + 1:pos + 3], "big")
        if length < 2 or pos + 1 + length > len(data):
            return None
        if marker in (0xC0, 0xC1, 0xC2) and length >= 8:
            size = (int.from_bytes(data[pos + 6:pos + 8], "big"),
                    int.from_bytes(data[pos + 4:pos + 6], "big"))
        if marker == 0xDA:
            return size if length >= 6 and pos + 1 + length < len(data) - 2 else None
        pos += 1 + length
    return None


def png_size(data):
    if len(data) < 45 or not data.startswith(PNG_HEADER) or not data.endswith(PNG_END):
        return None
    size = (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"))
    view = memoryview(data)
    pos = 8
    has_pixels = False
    while pos + 12 <= len(data):
        length = int.from_bytes(view[pos:pos + 4], "big")
        kind = data[pos + 4:pos + 8]
        end = pos + length + 8
        if end + 4 > len(data) or crc32(view[pos + 4:end]) != int.from_bytes(view[end:end + 4], "big"):
            return None
        if kind == b"IDAT" and length:
            has_pixels = True
        if kind == b"IEND":
            return size if has_pixels and end + 4 == len(data) else None
        pos = end + 4
    return None


def media_type(data):
    mime = "image/png"
    size = png_size(data)
    if size is None:
        size = jpeg_size(data)
        mime = "image/jpeg"
    if size is None:
        raise svc.RuleError("PNG 또는 JPEG 이미지 파일을 선택해 주세요.")
    width, height = size
    if not (0 < width <= 6000 and 0 < height <= 6000 and width * height <= 20_000_000):
        raise svc.RuleError("이미지의 가로·세로 크기를 줄여 주세요.")
    return mime


def read(fields):
    uploaded = fields.get("image_file")
    encoded = fields.get("image_payload", "")
    if uploaded is not None:
        if not isinstance(uploaded, tuple):
            raise svc.RuleError("첨부 이미지 형식을 확인해 주세요.")
        name, data = uploaded
    elif fields.get("remove_image") == "1" or not encoded:
        return None
    else:
        name = fields.get("image_name", "")
        if len(encoded) > MAX_ENCODED_LENGTH:
            raise svc.RuleError("이미지는 512KB까지 첨부할 수 있습니다.")
        try:
            data = b64decode(encoded, validate=True)
        except (Base64Error, ValueError) as exc:
            raise svc.RuleError("첨부 이미지 형식을 확인해 주세요.") from exc
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    if re.search(r"[\x00-\x1f\x7f]", name):
        raise svc.RuleError("첨부 파일 이름을 확인해 주세요.")
    name = svc.clean(name, "첨부 파일 이름", required=True, limit=150)
    if len(data) > MAX_IMAGE_BYTES:
        raise svc.RuleError("이미지는 512KB까지 첨부할 수 있습니다.")
    return Image(name, media_type(data), data)
