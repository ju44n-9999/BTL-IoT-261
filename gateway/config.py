"""Non-secret defaults for the local gateway."""

# Examples: "/dev/ttyACM0" on Linux, "COM3" on Windows.
SERIAL_PORT = None
SERIAL_BAUD = 115200

MQTT_HOST = "app.coreiot.io"
MQTT_PORT = None  # Select 1883 or 8883 based on MQTT_TLS when unset.
MQTT_TLS = False
MQTT_CONNECT_TIMEOUT_SECONDS = 3
DEVICE_NAME = "vending-machine-01"

EMPTY_THRESHOLD_MM = 150
TELEMETRY_TIMEOUT_SECONDS = 5
RPC_TIMEOUT_SECONDS = 3
PAYMENT_TIMEOUT_SECONDS = 6
RETRY_INTERVAL_SECONDS = 2
