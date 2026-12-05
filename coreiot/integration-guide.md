# CoreIOT integration checklist

Follow `docs/coreiot.md`. The connector code is in `backend/app/integrations/coreiot/`. Leave `COREIOT_ENABLED=false` until the host and token exist. Buffered telemetry remains in `sync_outbox` and is mapped when the connector connects.
