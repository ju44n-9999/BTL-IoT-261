#!/bin/sh
set -eu
mkdir -p /mosquitto/data
rm -f /mosquitto/data/passwd
mosquitto_passwd -b -c /mosquitto/data/passwd "${MQTT_USERNAME}" "${MQTT_PASSWORD}"
mosquitto_passwd -b /mosquitto/data/passwd "${MQTT_DEVICE_USERNAME}" "${MQTT_DEVICE_PASSWORD}"
chown -R mosquitto:mosquitto /mosquitto/data
exec su -s /bin/sh mosquitto -c 'exec mosquitto -c /mosquitto/config/mosquitto.conf'
