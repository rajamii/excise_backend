from __future__ import annotations
import io
import mimetypes
import os
import re
import uuid
from pathlib import Path
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers

_DANGEROUS_EXTENSIONS = {
    '.asp', '.aspx', '.bat', '.cgi', '.cmd', '.com', '.dll', '.exe', '.hta',
    '.htm', '.html', '.jar', '.js', '.jse', '.jsp', '.msi', '.php', '.phtml',
    '.pl', '.ps1', '.py', '.scr', '.sh', '.shtm', '.shtml', '.svg', '.vbe',
    '.vbs', '.wsf', '.wsh',
}

_EXECUTABLE_SIGNATURES = (
    b'MZ',                # Windows PE/DOS executable
    b'\x7fELF',           # Linux ELF binary
    b'\xfe\xed\xfa\xce',  # Mach-O 32-bit
    b'\xfe\xed\xfa\xcf',  # Mach-O 64-bit
    b'\xce\xfa\xed\xfe',  # Mach-O 32-bit (reverse)
    b'\xcf\xfa\xed\xfe',  # Mach-O 64-bit (reverse)
    b'\xca\xfe\xba\xbe',  # Mach-O / Java class
    b'#!',                # Shell / script shebang
    b'<?php',             # PHP script
    b'<script',           # HTML/JS payload
    b'<html',             # HTML document
    b'<svg',              # SVG (can embed JS)
)

_PDF_DANGEROUS_TOKENS = re.compile(
    rb'/(JavaScript|JS|Launch|OpenAction|AA|RichMedia|EmbeddedFile)\b',
    re.IGNORECASE,
)

# Prevent decompression bombs (e.g., 100MP malicious images)
Image.MAX_IMAGE_PIXELS = 25_000_000


def secure_upload_filename(filename: str, *, default_extension: str = '.bin') -> str:
    base_name = os.path.basename(str(filename or '')).strip()
    extension = Path(base_name).suffix.lower()
    if not extension or len(extension) > 10 or extension in _DANGEROUS_EXTENSIONS:
        extension = default_extension
    if not extension.startswith('.'):
        extension = f'.{extension}'
    return f"{uuid.uuid4().hex}{extension}"


def _read_all_bytes(uploaded_file) -> bytes:
    uploaded_file.seek(0)
    raw = uploaded_file.read()
    uploaded_file.seek(0)
    return raw


def _validate_and_reencode_image(raw: bytes, *, extension: str, field_name: str, label: str) -> ContentFile:
    """Decodes, verifies, and cleanly re-encodes JPEG/PNG images to strip hidden payloads."""
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.verify()

        with Image.open(io.BytesIO(raw)) as img:
            detected_format = (img.format or '').upper()
            if extension in {'.jpg', '.jpeg'} and detected_format != 'JPEG':
                raise serializers.ValidationError({field_name: f"{label} is not a valid JPEG image."})
            if extension == '.png' and detected_format != 'PNG':
                raise serializers.ValidationError({field_name: f"{label} is not a valid PNG image."})

            img = ImageOps.exif_transpose(img)
            out = io.BytesIO()
            if detected_format == 'JPEG':
                if img.mode not in ('RGB', 'L'):
                    img = img.convert('RGB')
                img.save(out, format='JPEG', quality=90, optimize=True)
                clean_ext = '.jpg'
                clean_mime = 'image/jpeg'
            else:
                img.save(out, format='PNG', optimize=True)
                clean_ext = '.png'
                clean_mime = 'image/png'

            sanitized = ContentFile(out.getvalue(), name=f"{uuid.uuid4().hex}{clean_ext}")
            sanitized.content_type = clean_mime
            return sanitized
    except serializers.ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise serializers.ValidationError({field_name: f"{label} is corrupted or not a valid image file."})


def _validate_pdf_bytes(raw: bytes, *, field_name: str, label: str) -> None:
    """Validates PDF magic header, structural integrity, and blocks active executable triggers."""
    if not re.match(rb'^%PDF-1\.[0-7]|^%PDF-2\.0', raw[:16]):
        raise serializers.ValidationError({field_name: f"{label} is not a valid PDF file."})

    if b'%%EOF' not in raw[-2048:]:
        raise serializers.ValidationError({field_name: f"{label} appears truncated or invalid (missing PDF EOF)."})

    if _PDF_DANGEROUS_TOKENS.search(raw):
        raise serializers.ValidationError({
            field_name: f"{label} contains active scripts or embedded actions that are not permitted."
        })

    # Deep structural parse if pypdf or PyPDF2 is installed
    pdf_reader_cls = None
    try:
        from pypdf import PdfReader as pdf_reader_cls 
    except ImportError:
        try:
            from PyPDF2 import PdfReader as pdf_reader_cls
        except ImportError:
            pdf_reader_cls = None

    if pdf_reader_cls is not None:
        try:
            reader = pdf_reader_cls(io.BytesIO(raw))
            if len(reader.pages) < 1:
                raise serializers.ValidationError({field_name: f"{label} contains no readable PDF pages."})
        except serializers.ValidationError:
            raise
        except Exception:
            raise serializers.ValidationError({field_name: f"{label} failed PDF structure verification."})


def validate_uploaded_file(
    uploaded_file,
    *,
    field_name: str,
    label: str,
    allowed_extensions: set[str],
    allowed_content_types: set[str] | None = None,
    max_size_mb: int = 5,
    reencode_images: bool = True,
):
    """
    Validates an uploaded file on the server (extension, size, magic bytes,
    executable signature denylist, image decode/re-encode, and PDF structure).
    Returns the sanitized file (re-encoded ContentFile for images, or original file for PDFs).
    """
    if uploaded_file is None:
        return None

    file_name = str(getattr(uploaded_file, "name", "") or "")
    if not file_name.strip():
        raise serializers.ValidationError({field_name: f"{label} is required."})

    suffixes = [suffix.lower() for suffix in Path(file_name).suffixes]
    if not suffixes:
        expected = ", ".join(sorted(allowed_extensions))
        raise serializers.ValidationError({field_name: f"{label} must use one of these file types: {expected}."})

    if any(suffix in _DANGEROUS_EXTENSIONS for suffix in suffixes):
        raise serializers.ValidationError({field_name: f"{label} uses a prohibited file type."})

    extension = Path(file_name).suffix.lower()
    if extension not in allowed_extensions:
        expected = ", ".join(sorted(allowed_extensions))
        raise serializers.ValidationError({field_name: f"{label} must use one of these file types: {expected}."})

    file_size = getattr(uploaded_file, "size", None)
    if not isinstance(file_size, int) or file_size <= 0:
        raise serializers.ValidationError({field_name: f"{label} cannot be empty."})
    if file_size > max_size_mb * 1024 * 1024:
        raise serializers.ValidationError({field_name: f"{label} must be smaller than {max_size_mb} MB."})

    if allowed_content_types:
        content_type = str(getattr(uploaded_file, "content_type", "") or "").strip().lower()
        if not content_type:
            content_type = (mimetypes.guess_type(file_name)[0] or "").strip().lower()
        if content_type and content_type not in allowed_content_types:
            expected = ", ".join(sorted(allowed_content_types))
            raise serializers.ValidationError({field_name: f"{label} must be a valid {expected} file."})

    if not hasattr(uploaded_file, 'read'):
        return uploaded_file

    raw = _read_all_bytes(uploaded_file)
    if not raw:
        raise serializers.ValidationError({field_name: f"{label} cannot be empty."})

    # Strictly block executables & script signatures regardless of extension/MIME
    head_stripped = raw[:64].lstrip()
    for sig in _EXECUTABLE_SIGNATURES:
        if raw.startswith(sig) or head_stripped.lower().startswith(sig.lower()):
            raise serializers.ValidationError({field_name: f"{label} contains prohibited executable content."})

    # Format-specific deep validation
    if extension == '.pdf':
        _validate_pdf_bytes(raw, field_name=field_name, label=label)
        return uploaded_file

    if extension in {'.jpg', '.jpeg', '.png'}:
        if extension in {'.jpg', '.jpeg'} and not raw.startswith(b'\xff\xd8\xff'):
            raise serializers.ValidationError({field_name: f"{label} content does not match JPEG signature."})
        if extension == '.png' and not raw.startswith(b'\x89PNG\r\n\x1a\n'):
            raise serializers.ValidationError({field_name: f"{label} content does not match PNG signature."})

        if reencode_images:
            return _validate_and_reencode_image(raw, extension=extension, field_name=field_name, label=label)
        return uploaded_file

    raise serializers.ValidationError({field_name: f"{label} uses an unsupported file format."})