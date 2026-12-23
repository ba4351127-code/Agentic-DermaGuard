class Problem(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def missing():
    return Problem(404, "NOT_FOUND", "Requested resource was not found.")
