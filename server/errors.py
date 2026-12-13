"""统一错误对象：`{"error": {code, message, details}}`。"""

from __future__ import annotations


class ApiError(Exception):
    def __init__(self, code: str, status: int, message: str, details=None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.message = message
        self.details = details
