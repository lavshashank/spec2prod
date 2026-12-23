class ProviderError(Exception):
    """An error response from the provider, with its documented code."""

    def __init__(self, code, message, http_status):
        super().__init__(f"{code}: {message} (HTTP {http_status})")
        self.code = code
        self.message = message
        self.http_status = http_status
