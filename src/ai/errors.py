"""Errors that require stopping AI work rather than retrying each item."""


class AIProviderUnavailableError(RuntimeError):
    """The account, permission, configuration, or allowance needs user action."""


class AllProvidersFailedError(RuntimeError):
    def __init__(self, message: str, can_recover: bool):
        super().__init__(message)
        self.can_recover = can_recover


_PERMANENT_STATUSES = {401, 402, 403, 404}
_PERMANENT_MESSAGES = (
    "missing api key", "api key not valid", "api key expired", "credit balance is too low", "insufficient_quota",
)


def should_retry(exc: BaseException) -> bool:
    if not isinstance(exc, Exception) or isinstance(exc, AIProviderUnavailableError):
        return False
    if isinstance(exc, AllProvidersFailedError):
        return exc.can_recover
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    message = str(exc).lower()
    return status not in _PERMANENT_STATUSES and not any(text in message for text in _PERMANENT_MESSAGES)
