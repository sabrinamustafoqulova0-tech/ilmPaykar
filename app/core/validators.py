"""
Common validators and constants for input validation.
"""

import re
from typing import Optional
from fastapi import HTTPException, status


# ============================================
# Validation constants
# ============================================

# Pagination
MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 20

# Search
MIN_SEARCH_LENGTH = 2
MAX_SEARCH_LENGTH = 100

# Bulk operations
MAX_BULK_IDS = 1000
MAX_BULK_ITEMS = 500

# Text fields
MAX_TITLE_LENGTH = 255
MAX_DESCRIPTION_LENGTH = 5000
MAX_COMMENT_LENGTH = 2000
MAX_MESSAGE_LENGTH = 10000

# File uploads
MAX_FILE_SIZE_MB = 50
MAX_IMAGE_SIZE_MB = 10
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
ALLOWED_DOCUMENT_EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov"}

# Phone
PHONE_REGEX = re.compile(r"^992\d{9}$")

# OTP
OTP_REGEX = re.compile(r"^\d{6}$")


# ============================================
# Validation functions
# ============================================

def validate_phone(phone: str) -> str:
    """
    Validate and normalize phone number.

    Args:
        phone: Phone number string

    Returns:
        Normalized phone number (992XXXXXXXXX)

    Raises:
        HTTPException: If phone is invalid
    """
    # Remove common formatting
    normalized = phone.replace("+", "").replace(" ", "").replace("-", "")
    normalized = normalized.replace("(", "").replace(")", "")

    # Add country code if missing
    if not normalized.startswith("992"):
        normalized = "992" + normalized.lstrip("0")

    # Validate format
    if not PHONE_REGEX.match(normalized):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Неверный формат номера телефона. Ожидается: 992XXXXXXXXX"
        )

    return normalized


def validate_otp(code: str) -> str:
    """
    Validate OTP code format.

    Args:
        code: OTP code string

    Returns:
        Validated code

    Raises:
        HTTPException: If code is invalid
    """
    if not OTP_REGEX.match(code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Неверный формат кода. Ожидается 6 цифр."
        )

    return code


def validate_search(search: Optional[str]) -> Optional[str]:
    """
    Validate search string.

    Args:
        search: Search query

    Returns:
        Validated search string or None

    Raises:
        HTTPException: If search is invalid
    """
    if not search:
        return None

    search = search.strip()

    if len(search) < MIN_SEARCH_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Поиск должен содержать минимум {MIN_SEARCH_LENGTH} символа"
        )

    if len(search) > MAX_SEARCH_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Поиск не должен превышать {MAX_SEARCH_LENGTH} символов"
        )

    return search


def validate_bulk_ids(ids: list[int], max_ids: int = MAX_BULK_IDS) -> list[int]:
    """
    Validate bulk operation ID list.

    Args:
        ids: List of IDs
        max_ids: Maximum allowed IDs

    Returns:
        Validated list of unique IDs

    Raises:
        HTTPException: If validation fails
    """
    if not ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Список ID не может быть пустым"
        )

    if len(ids) > max_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Максимальное количество ID: {max_ids}"
        )

    # Remove duplicates while preserving order
    seen = set()
    unique_ids = []
    for id_ in ids:
        if id_ not in seen:
            seen.add(id_)
            unique_ids.append(id_)

    return unique_ids


def validate_file_extension(
    filename: str,
    allowed_extensions: set[str]
) -> str:
    """
    Validate file extension.

    Args:
        filename: Original filename
        allowed_extensions: Set of allowed extensions (with dot)

    Returns:
        Lowercase extension

    Raises:
        HTTPException: If extension is not allowed
    """
    if not filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Имя файла не указано"
        )

    # Get extension
    ext = ""
    if "." in filename:
        ext = "." + filename.rsplit(".", 1)[1].lower()

    if ext not in allowed_extensions:
        allowed = ", ".join(sorted(allowed_extensions))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Недопустимый формат файла. Разрешены: {allowed}"
        )

    return ext


def validate_file_size(
    content_length: int,
    max_size_mb: int = MAX_FILE_SIZE_MB
) -> None:
    """
    Validate file size.

    Args:
        content_length: File size in bytes
        max_size_mb: Maximum size in megabytes

    Raises:
        HTTPException: If file is too large
    """
    max_bytes = max_size_mb * 1024 * 1024

    if content_length > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Файл слишком большой. Максимум: {max_size_mb} MB"
        )


def validate_pagination(
    page: int,
    page_size: int,
    max_page_size: int = MAX_PAGE_SIZE
) -> tuple[int, int]:
    """
    Validate pagination parameters.

    Args:
        page: Page number (1-indexed)
        page_size: Items per page
        max_page_size: Maximum page size

    Returns:
        Tuple of (page, page_size)

    Raises:
        HTTPException: If parameters are invalid
    """
    if page < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Номер страницы должен быть >= 1"
        )

    if page_size < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Размер страницы должен быть >= 1"
        )

    if page_size > max_page_size:
        page_size = max_page_size

    return page, page_size
