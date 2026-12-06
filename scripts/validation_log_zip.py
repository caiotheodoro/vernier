"""In-memory access to the one-member zip shape used for hosted validation-log artifacts.

GitHub serves a validation-log artifact as zip bytes. The evidence archive keeps those bytes
exactly and never extracts them to disk; consumers that need the log open the zip in memory.
This module is only the container operation. It does not decide that the member is canonical
`validation-log-v2` (`scripts/validation_log.py` does), that the artifact is acceptable
(`scripts/evidence_archive.py` rule 15 does), or that it is release-safe
(`scripts/check_release_hygiene.py` does).
"""

from __future__ import annotations

import io
import struct
import zipfile
import zlib
from dataclasses import dataclass

VALIDATION_LOG_MEMBER = "validate.log"


def single_member_payload(data: bytes, member: str = VALIDATION_LOG_MEMBER) -> tuple[bytes | None, str | None]:
    """Return `(payload, None)` for a zip with exactly one non-directory member, else `(None, why)`.

    The failure wording is the evidence archive's container wording so refactoring the check
    through this helper changes no evidence semantics.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = [info for info in archive.infolist() if not info.is_dir()]
            if len(infos) != 1 or infos[0].filename != member:
                names = ", ".join(info.filename for info in infos) or "none"
                return None, f"the zip does not hold exactly one member named {member} (members: {names})"
            payload = archive.read(infos[0])
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        return None, f"the artifact bytes are not a readable zip: {exc}"
    return payload, None


@dataclass(frozen=True)
class _MemberLayout:
    flag_bits: int
    compress_type: int
    crc: int
    compressed_size: int
    file_size: int
    filename: bytes
    extra_length: int
    compressed_start: int
    compressed_end: int
    central_directory_start: int
    descriptor_values: tuple[int, int, int] | None


def _member_layout(data: bytes, info: zipfile.ZipInfo) -> _MemberLayout | None:
    """The contiguous local-member layout, or None when the fixed header cannot be read."""
    offset = info.header_offset
    if offset < 0 or offset + 30 > len(data) or data[offset : offset + 4] != b"PK\x03\x04":
        return None
    try:
        (
            _version_needed,
            flag_bits,
            compress_type,
            _mod_time,
            _mod_date,
            crc,
            compressed_size,
            file_size,
            filename_length,
            extra_length,
        ) = struct.unpack_from("<5H3I2H", data, offset + 4)
    except struct.error:
        return None
    name_start = offset + 30
    name_end = name_start + filename_length
    compressed_start = name_end + extra_length
    compressed_end = compressed_start + info.compress_size
    if compressed_end > len(data):
        return None
    filename = data[name_start:name_end]
    central_start = compressed_end
    descriptor_values = None
    if flag_bits & 0x8:
        if data[central_start : central_start + 4] == b"PK\x07\x08":
            if central_start + 16 > len(data):
                return None
            descriptor_values = struct.unpack_from("<III", data, central_start + 4)
            central_start += 16
        else:
            if central_start + 12 > len(data):
                return None
            descriptor_values = struct.unpack_from("<III", data, central_start)
            central_start += 12
    return _MemberLayout(
        flag_bits=flag_bits,
        compress_type=compress_type,
        crc=crc,
        compressed_size=compressed_size,
        file_size=file_size,
        filename=filename,
        extra_length=extra_length,
        compressed_start=compressed_start,
        compressed_end=compressed_end,
        central_directory_start=central_start,
        descriptor_values=descriptor_values,
    )


def _compressed_stream_findings(info: zipfile.ZipInfo, compressed: bytes) -> list[str]:
    """Whether the compressed member bytes are exactly one readable stream of the member."""
    if info.compress_type == zipfile.ZIP_STORED:
        return []
    if info.compress_type != zipfile.ZIP_DEFLATED:
        return [f"the member uses compression method {info.compress_type}, not stored or deflate"]
    decompressor = zlib.decompressobj(-15)
    try:
        payload = decompressor.decompress(compressed) + decompressor.flush()
    except zlib.error as exc:
        return [f"the member's deflate stream is not readable: {exc}"]
    findings = []
    if not decompressor.eof or decompressor.unused_data or decompressor.unconsumed_tail:
        findings.append("the member's deflate stream does not end exactly at the compressed data's end")
    if len(payload) != info.file_size or zlib.crc32(payload) != info.CRC:
        findings.append("the member's decompressed bytes do not carry the central directory's size and CRC")
    return findings


def _central_directory_findings(data: bytes, info: zipfile.ZipInfo, member: str, start: int, eocd: int) -> list[str]:
    """Whether the one central-directory record ends exactly at the EOCD record."""
    if start < 0 or start + 46 > len(data) or data[start : start + 4] != b"PK\x01\x02":
        return ["the central-directory member header is unreadable"]
    try:
        (
            _version_made,
            _version_needed,
            _flag_bits,
            _compress_type,
            _mod_time,
            _mod_date,
            _crc,
            _compressed_size,
            _file_size,
            filename_length,
            extra_length,
            comment_length,
            disk_start,
            _internal_attributes,
            _external_attributes,
            local_header_offset,
        ) = struct.unpack_from("<6H3I5H2I", data, start + 4)
    except struct.error:
        return ["the central-directory member header is unreadable"]
    findings = []
    name_start = start + 46
    name_end = name_start + filename_length
    end = name_end + extra_length + comment_length
    if end > len(data):
        return ["the central-directory member header is unreadable"]
    if data[name_start:name_end] != member.encode("utf-8"):
        findings.append("the central-directory member name is not the archive member name")
    if extra_length:
        findings.append("the member carries a central-directory extra field")
    if comment_length:
        findings.append("the member carries a comment")
    if disk_start:
        findings.append("the member is recorded as starting on another disk")
    if local_header_offset != info.header_offset:
        findings.append("the central-directory and member local-header offsets disagree")
    if eocd >= 0 and end != eocd:
        findings.append("bytes or padding follow the central-directory member record")
    return findings


def simple_container_findings(data: bytes, member: str = VALIDATION_LOG_MEMBER) -> list[str]:
    """Why zip bytes are not the simple container release hygiene is willing to exempt.

    This is deliberately stricter than evidence acceptance: exact evidence may preserve any zip
    GitHub served, but the release gate does not get a general binary-archive hole. The simple
    shape has one contiguous stored-or-deflate member, no encryption, comments, local or central
    extra fields, prepended bytes, member/central-directory padding, trailing bytes, or trailing
    data inside the deflate stream. A future artifact outside that shape is evidence for a
    fresh dated decision, not something silently admitted here.
    """
    findings: list[str] = []
    eocd = data.rfind(b"PK\x05\x06")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = [info for info in archive.infolist() if not info.is_dir()]
            if len(infos) == 1 and infos[0].filename == member:
                info = infos[0]
                if info.flag_bits & 0x1:
                    findings.append("the member is encrypted")
                if info.extra:
                    findings.append("the member carries a central-directory extra field")
                if info.comment:
                    findings.append("the member carries a comment")
                layout = _member_layout(data, info)
                if layout is None:
                    findings.append("the local member header is unreadable")
                else:
                    if layout.flag_bits != info.flag_bits or layout.compress_type != info.compress_type:
                        findings.append("the local and central member metadata disagree")
                    local_sizes = (layout.crc, layout.compressed_size, layout.file_size)
                    central_sizes = (info.CRC, info.compress_size, info.file_size)
                    if layout.flag_bits & 0x8:
                        if local_sizes != (0, 0, 0):
                            findings.append("the data-descriptor member carries nonzero local CRC or sizes")
                    elif local_sizes != central_sizes:
                        findings.append("the local and central member CRC or sizes disagree")
                    if layout.filename != member.encode("utf-8"):
                        findings.append("the local member name is not the central member name")
                    if layout.extra_length:
                        findings.append("the member carries a local extra field")
                    if layout.descriptor_values is not None and layout.descriptor_values != (info.CRC, info.compress_size, info.file_size):
                        findings.append("the data descriptor does not carry the central directory's CRC and sizes")
                    if layout.central_directory_start != archive.start_dir:
                        findings.append("bytes or padding separate the member from the central directory")
                    compressed = data[layout.compressed_start : layout.compressed_end]
                    findings.extend(_compressed_stream_findings(info, compressed))
                findings.extend(_central_directory_findings(data, info, member, archive.start_dir, eocd))
            if archive.comment:
                findings.append("the archive carries a comment")
    except (OSError, RuntimeError, zipfile.BadZipFile):
        return findings
    if not data.startswith(b"PK\x03\x04"):
        findings.append("bytes precede the first local member header")
    if eocd < 0 or eocd + 22 + _comment_length(data, eocd) != len(data):
        findings.append("bytes follow the end of the central directory")
    return findings


def _comment_length(data: bytes, eocd: int) -> int:
    if eocd < 0 or eocd + 22 > len(data):
        return 0
    return int.from_bytes(data[eocd + 20 : eocd + 22], "little")
