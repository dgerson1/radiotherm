"""Utils for radiotherm."""

from homeassistant.util import dt as dt_util

from .client import RadioThermClient


async def async_set_time(client: RadioThermClient) -> None:
    """Sync time to the thermostat."""
    # Calling this clears any local temperature override and
    # reverts to the scheduled temperature.
    now = dt_util.now()
    await client.async_post_checked(
        "tstat",
        {
            "time": {
                "day": now.weekday(),
                "hour": now.hour,
                "minute": now.minute,
            }
        },
    )
