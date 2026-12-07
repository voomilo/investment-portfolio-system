class DomainError(Exception):
    code = "DOMAIN_ERROR"


class NotFoundError(DomainError):
    code = "NOT_FOUND"


class ForbiddenError(DomainError):
    code = "FORBIDDEN"


class UnauthenticatedError(DomainError):
    code = "UNAUTHENTICATED"


class DomainValidationError(DomainError):
    code = "INVALID_INPUT"


class ConflictError(DomainError):
    code = "CONFLICT"


class PreconditionError(DomainError):
    code = "FAILED_PRECONDITION"


class ServiceUnavailableError(DomainError):
    code = "SERVICE_UNAVAILABLE"
