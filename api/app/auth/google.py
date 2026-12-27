"""Verifying a Google ID token with Google's own library (the hosted copy only).

The browser gets an ID token (a JWT signed by Google) from Sign in with Google and sends it here.
It is trusted only after our own check: the signature against Google's published certificates,
`aud` is our client id, `iss` is Google, it has not expired, and the email is verified.
"""

import time
from dataclasses import dataclass
from functools import cache
from typing import Any

from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
CLOCK_SKEW_S = 10  # our clock and Google's are never exactly equal


class InvalidGoogleToken(Exception):
    """Not a valid token for this app."""


class UnverifiedGoogleEmail(Exception):
    """Google has not verified that this person owns the email."""


class GoogleUnavailable(Exception):
    """Google's certificates could not be read, so no token can be checked now."""


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    age_s: float  # since Google issued the token
    # Google runs this mailbox (Gmail or Workspace). Any other address it checked only once, when
    # the Google account was made, and it advises to ask for a password as well.
    owns_mailbox: bool


@cache
def _transport() -> google_requests.Request:
    return google_requests.Request()


def _certs_request(url: str, method: str = "GET", **kwargs: Any) -> Any:
    """Fetches Google's public certificates (tests replace this with a fake)."""
    return _transport()(url, method=method, **{"timeout": 10, **kwargs})


def verify_google_token(token: str, client_id: str) -> GoogleIdentity:
    try:
        claims = id_token.verify_oauth2_token(
            token,
            lambda *args, **kwargs: _certs_request(*args, **kwargs),
            client_id,
            clock_skew_in_seconds=CLOCK_SKEW_S,
        )
    except TransportError as exc:
        raise GoogleUnavailable from exc
    except (ValueError, GoogleAuthError) as exc:
        raise InvalidGoogleToken from exc
    sub, email = claims.get("sub"), claims.get("email")
    if claims.get("iss") not in ISSUERS or not sub or not email:
        raise InvalidGoogleToken
    if claims.get("email_verified") is not True:
        raise UnverifiedGoogleEmail
    owns_mailbox = str(email).lower().endswith("@gmail.com") or bool(claims.get("hd"))
    return GoogleIdentity(str(sub), str(email), time.time() - claims["iat"], owns_mailbox)
