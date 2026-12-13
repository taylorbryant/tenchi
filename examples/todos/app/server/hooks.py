"""HTTP-boundary hooks.

Authentication lives here; business authorization belongs in use cases.
"""

import hmac
import os

from app.server.context import AppContext
from app.shared.errors import unauthorized
from tenchi.errors import AppError
from tenchi.server import RequestInfo


def require_api_key(info: RequestInfo, context: AppContext) -> None:
    """Reject requests that lack the configured API key.

    Set ``TODOS_API_KEY`` to an ASCII key to enable this check. Non-ASCII
    keys are rejected. Leave it unset for an open local quickstart.
    Explicit contract metadata keeps the OpenAPI document and health
    route public either way.
    """
    expected = os.environ.get("TODOS_API_KEY")
    if expected is None:
        return
    if info.contract.public:
        return
    provided = info.headers.get("x-api-key", "")
    # Constant-time comparison: a plain != leaks key prefixes via timing.
    if (
        not provided.isascii()
        or not expected.isascii()
        or not hmac.compare_digest(provided, expected)
    ):
        raise AppError(unauthorized)
