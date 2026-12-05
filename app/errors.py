"""Errores que la interfaz puede mostrar tal cual."""


class AppError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "error"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
