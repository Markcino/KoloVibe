"""One error type for handlers; the dispatcher turns it into the contract's {"detail", "code"} shape (P2Error)."""


class ApiError(Exception):
    def __init__(self, status, detail, code):
        super().__init__(detail)
        self.status, self.detail, self.code = status, detail, code


def not_found():
    """Unknown and not-entitled objects get the same answer, so existence is never disclosed."""
    return ApiError(404, "Not found", "not_found")


def invalid():
    return ApiError(400, "Invalid request", "invalid_request")


def conflict(code, detail="Request conflicts with the current state"):
    return ApiError(409, detail, code)
