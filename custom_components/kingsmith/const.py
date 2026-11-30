"""Constants for the Kingsmith WalkingPad integration."""

DOMAIN = "kingsmith"

CONF_WEIGHT = "weight"
DEFAULT_WEIGHT = 70.0  # kg, used for the calorie estimate until it is configured
MIN_WEIGHT = 30
MAX_WEIGHT = 250

SERVICE_UUID = "0000fe00-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000fe01-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "0000fe02-0000-1000-8000-00805f9b34fb"

# Device Information service
MODEL_UUID = "00002a24-0000-1000-8000-00805f9b34fb"
FIRMWARE_UUID = "00002a28-0000-1000-8000-00805f9b34fb"

# The vendor app asks for the status every 2 seconds.
POLL_SECONDS = 2
# No reply for this long while connected means the link is dead.
STALE_AFTER_SECONDS = 20
