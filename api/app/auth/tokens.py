from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt

TokenType = Literal["access", "refresh"]
ALGORITHM = "HS256"


class InvalidToken(Exception):
    pass


@dataclass(frozen=True)
class TokenUser:
    id: str
    version: int  # bumped on logout-everywhere and account deletion, which voids old tokens


def issue_token(user: TokenUser, kind: TokenType, secret: str, ttl: timedelta) -> str:
    now = datetime.now(UTC)
    claims = {"sub": user.id, "ver": user.version, "type": kind, "iat": now, "exp": now + ttl}
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def read_token(token: str, kind: TokenType, secret: str) -> TokenUser:
    try:
        claims = jwt.decode(token, secret, algorithms=[ALGORITHM], options={"require": ["exp"]})
    except jwt.PyJWTError as exc:
        raise InvalidToken(str(exc)) from exc
    if claims.get("type") != kind:
        raise InvalidToken("wrong token type")
    return TokenUser(id=str(claims["sub"]), version=int(claims["ver"]))
