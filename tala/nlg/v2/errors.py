class NLGModelValidationError(ValueError):
    """Raised when native V2 model data violates its schema."""
    def __init__(self, diagnostics):
        self.diagnostics = tuple(diagnostics)
        message = "Invalid NLG V2 model:\n" + "\n".join(f"- {diagnostic}" for diagnostic in self.diagnostics)
        super().__init__(message)


class NLGMoveValidationError(ValueError):
    """Raised when the move input does not meet the V2 request contract."""


class NLGGenerationError(ValueError):
    """Raised when a matched V2 rule cannot produce a complete response."""


class NLGContextResolutionError(NLGGenerationError):
    """Raised when a required caller-provided context value is unavailable."""


class NLGWordingResolutionError(NLGGenerationError):
    """Raised when a move-content or context reference cannot be realized."""


class NLGNoRuleMatchedError(NLGGenerationError):
    """Raised when no V2 rule matches a move or complete move list."""


class NLGCompositionError(NLGGenerationError):
    """Raised when realized segments cannot be composed into one response."""
