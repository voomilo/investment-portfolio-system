from threading import RLock

from fastapi import Request
from strawberry.fastapi import BaseContext

from app.application.commands import Commands
from app.bootstrap import Clients
from app.common.errors import UnauthenticatedError


class Context(BaseContext):
    def __init__(self, clients: Clients, token: str, lock=None, auth_error=False):
        super().__init__()
        self.clients = clients
        self.token = token
        self.auth_error = auth_error
        self.lock = lock or RLock()
        self.commands = Commands(clients)

    @property
    def actor(self):
        if self.auth_error:
            raise UnauthenticatedError("Используйте Authorization: Bearer <JWT>")
        return self.clients.accounts.validate_session(self.token)


def credentials(request):
    authorization = request.headers.getlist("authorization")
    legacy = request.headers.getlist("x-session-token")
    if len(authorization) > 1 or len(legacy) > 1:
        return "", True
    if authorization:
        parts = authorization[0].split()
        if len(parts) != 2 or parts[0].casefold() != "bearer":
            return "", True
        if legacy and legacy[0] != parts[1]:
            return "", True
        return parts[1], False
    return (legacy[0] if legacy else ""), False


async def get_context(request: Request):
    token, error = credentials(request)
    with request.app.state.runtime.clients() as clients:
        yield Context(clients, token, request.app.state.runtime.command_lock, auth_error=error)
