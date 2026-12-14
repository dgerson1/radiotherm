"""Async client for the Radio Thermostat REST API.

Raises TimeoutError on timeouts, OSError on connection problems,
ValueError for invalid paths or writes outside the local network, and
RadiothermTstatError when the thermostat itself reports an error.
"""

import asyncio
import ipaddress
import json
import logging
import re
import socket
from typing import Any

from aiohttp import ClientSession
import aiohttp

from .const import MAX_RESPONSE_BYTES, TIMEOUT

_LOGGER = logging.getLogger(__name__)

_PATH_RE = re.compile(r"^[A-Za-z0-9_/-]+$")

TSTAT_ERROR_FIELDS = (
    "temp",
    "tmode",
    "fmode",
    "override",
    "hold",
    "t_heat",
    "t_cool",
    "it_heat",
    "lt_cool",
    "a_heat",
    "a_cool",
    "a_mode",
    "t_type_post",
    "tstate",
    "fstate",
    "time",
    "program_mode",
    "ttarget",
)


class RadiothermTstatError(Exception):
    """The thermostat returned an error response."""


def _is_local_host(host: str) -> bool:
    """Return whether the host resolves to a local network address."""
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        try:
            addr = ipaddress.ip_address(socket.gethostbyname(host))
        except (OSError, ValueError):
            return False
    return addr.is_private


class RadioThermClient:
    """Minimal async client for the thermostat REST API."""

    def __init__(self, session: ClientSession, host: str) -> None:
        """Initialize the client."""
        self.session = session
        self.host = host

    @staticmethod
    def _raise_for_error_payload(content: Any) -> None:
        """Raise if the thermostat answered with an error payload."""
        if isinstance(content, dict) and (
            "error" in content or "error_msg" in content
        ):
            raise RadiothermTstatError(
                f"Error message from thermostat: {content}"
            )

    def _url(self, path: str) -> str:
        """Build and validate a request URL."""
        relative = path.strip("/")
        if not relative or not _PATH_RE.fullmatch(relative):
            raise ValueError(f"Invalid path: {path}")
        return f"http://{self.host}/{relative}"

    async def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> Any:
        """Perform a request and return the parsed body.

        An empty body returns None (these devices answer program writes
        with no body at all); a non-JSON body returns the raw text.
        """
        url = self._url(path)
        if method == "post" and not _is_local_host(self.host):
            raise ValueError(
                "Writes are restricted to thermostats on the local network"
            )
        try:
            async with asyncio.timeout(TIMEOUT):
                if method == "post":
                    response = await self.session.post(url, json=payload)
                else:
                    response = await self.session.get(url)
                body = await response.content.read(MAX_RESPONSE_BYTES)
        except TimeoutError:
            raise
        except aiohttp.ClientError as ex:
            raise OSError(str(ex)) from ex
        text = body.decode("utf-8", errors="replace") if body else ""
        if response.status != 200:
            raise RadiothermTstatError(
                f"HTTP {response.status} from {path}: {text[:200]}"
            )
        if not text.strip():
            return None
        try:
            return json.loads(text)
        except ValueError:
            return text

    async def async_get(self, path: str) -> Any:
        """Perform a raw GET request."""
        return await self._request("get", path)

    async def async_post(self, path: str, payload: dict[str, Any]) -> Any:
        """Perform a raw POST request."""
        return await self._request("post", path, payload)

    async def async_get_checked(self, path: str, name: str | None = None) -> Any:
        """GET an endpoint and validate the response.

        Returns the full envelope, or the named field out of it.
        """
        content = await self._request("get", path)
        self._raise_for_error_payload(content)
        if content is None:
            raise RadiothermTstatError(f"No data returned from {path}")
        return content.get(name) if name else content

    async def async_get_tstat(self) -> dict[str, Any]:
        """GET the full /tstat state, validating the well-known fields."""
        content = await self._request("get", "tstat")
        self._raise_for_error_payload(content)
        if not isinstance(content, dict):
            raise RadiothermTstatError("Invalid data returned from tstat")
        for field in TSTAT_ERROR_FIELDS:
            if content.get(field) == -1:
                raise RadiothermTstatError(
                    f"Error value from thermostat: {field} == -1"
                )
        return content

    async def async_post_checked(
        self, path: str, payload: dict[str, Any]
    ) -> None:
        """POST a value and validate the response."""
        content = await self._request("post", path, payload)
        self._raise_for_error_payload(content)
