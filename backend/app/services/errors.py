class OrderError(Exception):
    """A rule stopped an order, payment or deal action. `status` is the HTTP status to return."""

    def __init__(self, detail: str, status: int = 409) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status = status
