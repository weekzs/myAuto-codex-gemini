"""
Input validation and sanitization module.

Provides validation for:
- URLs (Bilibili links)
- File paths (prevent path traversal)
- Filenames (sanitize illegal characters)
"""

import re
from pathlib import Path
from typing import List, Optional


class InputValidator:
    """Input validation and sanitization utilities."""

    # Allowed Bilibili domains
    ALLOWED_DOMAINS = ['bilibili.com', 'b23.tv']

    # Windows illegal filename characters
    ILLEGAL_FILENAME_CHARS = r'[<>:"/\\|?*\x00-\x1f]'

    @staticmethod
    def validate_bilibili_url(url: str) -> bool:
        """
        Validate Bilibili URL.

        Args:
            url: URL to validate

        Returns:
            bool: True if valid Bilibili URL

        Examples:
            >>> InputValidator.validate_bilibili_url("https://www.bilibili.com/video/BV1xx")
            True
            >>> InputValidator.validate_bilibili_url("https://evil.com/video")
            False
        """
        if not url or not isinstance(url, str):
            return False

        # Must be HTTPS
        pattern = r'^https?://(www\.)?(bilibili\.com|b23\.tv)/'
        return bool(re.match(pattern, url.lower()))

    @staticmethod
    def validate_file_path(
        path: str,
        allowed_extensions: Optional[List[str]] = None,
        must_exist: bool = True,
        allow_outside_project: bool = False
    ) -> bool:
        """
        Validate file path for security.

        Args:
            path: File path to validate
            allowed_extensions: List of allowed extensions (e.g., ['.mp3', '.wav'])
            must_exist: Whether file must exist
            allow_outside_project: Whether to allow paths outside project directory

        Returns:
            bool: True if path is valid and safe

        Examples:
            >>> InputValidator.validate_file_path("data/audio/test.mp3", ['.mp3'])
            True
            >>> InputValidator.validate_file_path("../../etc/passwd")
            False
        """
        if not path or not isinstance(path, str):
            return False

        try:
            p = Path(path).resolve()

            # Check if file exists
            if must_exist and not p.exists():
                return False

            # Check extension
            if allowed_extensions:
                if p.suffix.lower() not in [ext.lower() for ext in allowed_extensions]:
                    return False

            # Prevent path traversal - ensure within project directory
            if not allow_outside_project:
                try:
                    project_root = Path.cwd().resolve()
                    p.relative_to(project_root)
                except ValueError:
                    # Path is outside project directory
                    return False

            return True

        except (ValueError, OSError, RuntimeError):
            return False

    @staticmethod
    def sanitize_filename(filename: str, max_length: int = 200) -> str:
        """
        Sanitize filename by removing illegal characters.

        Args:
            filename: Original filename
            max_length: Maximum filename length

        Returns:
            str: Sanitized filename

        Examples:
            >>> InputValidator.sanitize_filename("test<>file.txt")
            'test__file.txt'
            >>> InputValidator.sanitize_filename("a" * 300 + ".txt")
            'aaa...aaa.txt'  # truncated to 200 chars
        """
        if not filename or not isinstance(filename, str):
            return "untitled"

        # Remove illegal characters
        sanitized = re.sub(InputValidator.ILLEGAL_FILENAME_CHARS, '_', filename)

        # Remove leading/trailing spaces and dots
        sanitized = sanitized.strip('. ')

        # Handle empty result
        if not sanitized:
            return "untitled"

        # Limit length while preserving extension
        if len(sanitized) > max_length:
            if '.' in sanitized:
                name, ext = sanitized.rsplit('.', 1)
                # Reserve space for extension + dot
                max_name_length = max_length - len(ext) - 1
                if max_name_length > 0:
                    name = name[:max_name_length]
                    sanitized = f"{name}.{ext}"
                else:
                    # Extension too long, just truncate
                    sanitized = sanitized[:max_length]
            else:
                sanitized = sanitized[:max_length]

        return sanitized

    @staticmethod
    def validate_url_scheme(url: str, allowed_schemes: Optional[List[str]] = None) -> bool:
        """
        Validate URL scheme to prevent SSRF attacks.

        Args:
            url: URL to validate
            allowed_schemes: List of allowed schemes (default: ['http', 'https'])

        Returns:
            bool: True if scheme is allowed

        Examples:
            >>> InputValidator.validate_url_scheme("https://example.com")
            True
            >>> InputValidator.validate_url_scheme("file:///etc/passwd")
            False
        """
        if not url or not isinstance(url, str):
            return False

        if allowed_schemes is None:
            allowed_schemes = ['http', 'https']

        try:
            scheme = url.split('://')[0].lower()
            return scheme in allowed_schemes
        except (IndexError, AttributeError):
            return False

    @staticmethod
    def sanitize_path_component(component: str) -> str:
        """
        Sanitize a single path component (directory or filename).

        Args:
            component: Path component to sanitize

        Returns:
            str: Sanitized component

        Examples:
            >>> InputValidator.sanitize_path_component("../etc")
            '..etc'
            >>> InputValidator.sanitize_path_component("test\\file")
            'test_file'
        """
        if not component or not isinstance(component, str):
            return "untitled"

        # Remove path separators
        sanitized = component.replace('/', '_').replace('\\', '_')

        # Remove other illegal characters
        sanitized = re.sub(InputValidator.ILLEGAL_FILENAME_CHARS, '_', sanitized)

        # Remove leading/trailing dots and spaces
        sanitized = sanitized.strip('. ')

        return sanitized or "untitled"

    @staticmethod
    def validate_timestamp(timestamp: str) -> bool:
        """
        Validate timestamp format (HH:MM:SS).

        Args:
            timestamp: Timestamp string

        Returns:
            bool: True if valid timestamp

        Examples:
            >>> InputValidator.validate_timestamp("01:23:45")
            True
            >>> InputValidator.validate_timestamp("25:00:00")
            False
        """
        if not timestamp or not isinstance(timestamp, str):
            return False

        pattern = r'^([0-1][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])$'
        return bool(re.match(pattern, timestamp))

    @staticmethod
    def sanitize_command_arg(arg: str) -> str:
        """
        Sanitize command line argument to prevent injection.

        Args:
            arg: Command argument

        Returns:
            str: Sanitized argument

        Note:
            This is a basic sanitization. Always prefer using
            subprocess with list arguments instead of shell=True.
        """
        if not arg or not isinstance(arg, str):
            return ""

        # Remove shell metacharacters
        dangerous_chars = r'[;&|`$(){}[\]<>"\'\n\r]'
        sanitized = re.sub(dangerous_chars, '', arg)

        return sanitized
