from __future__ import annotations

import re
import typing

#: Request extension key used to select an isolated HTTP/2 header
#: compression group for a request.
H2_HEADER_SCOPE_EXTENSION = "h2_header_scope"

#: Internal key used for requests that omit ``h2_header_scope``.
#: User supplied group names are always 1..64 bytes and so can never
#: collide with this empty sentinel.
DEFAULT_H2_HEADER_SCOPE = b""

#: Group names are 1 to 64 ASCII bytes consisting only of letters,
#: digits, dots, underscores and hyphens. Matching is case sensitive.
_H2_HEADER_SCOPE_PATTERN = re.compile(rb"[A-Za-z0-9._-]{1,64}")


def validate_h2_header_scope(value: typing.Any) -> bytes:
    """
    Validate and normalize an ``h2_header_scope`` extension value.

    ``None`` (the extension being omitted) resolves to the independent
    default group. Any other value must be a ``bytes`` instance of 1 to
    64 characters from ``[A-Za-z0-9._-]``.

    Raises ``ValueError`` for any non-conforming value.
    """
    if value is None:
        return DEFAULT_H2_HEADER_SCOPE

    if not isinstance(value, bytes):
        raise ValueError(
            "The 'h2_header_scope' extension must be bytes of 1 to 64 "
            "ASCII characters from [A-Za-z0-9._-], "
            f"got {type(value).__name__}."
        )

    if _H2_HEADER_SCOPE_PATTERN.fullmatch(value) is None:
        raise ValueError(
            "The 'h2_header_scope' extension must be 1 to 64 bytes containing "
            "only ASCII letters, digits, '.', '_' or '-', "
            f"got {value!r}."
        )

    return value
