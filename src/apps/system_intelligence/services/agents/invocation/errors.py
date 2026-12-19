class SystemIntelligenceAgentError(Exception):
    """Raised when the agent runtime cannot be configured or invoked."""


def is_temperature_deprecated_error(exc: Exception) -> bool:
    messages = []
    current: BaseException | None = exc
    while current is not None:
        messages.append(str(current).lower())
        current = current.__cause__ or current.__context__
    message = "\n".join(messages)
    if "temperature" not in message and "sampling" not in message:
        return False
    return any(
        marker in message
        for marker in (
            "deprecated",
            "does not support",
            "not supported",
            "unsupported",
            "unsupportedparamserror",
            "only temperature=",
            "invalid temperature",
            "is allowed for this model",
            "only the default",
        )
    )
