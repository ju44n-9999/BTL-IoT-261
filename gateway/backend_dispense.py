"""Durable backend DISPENSE -> existing serial paymentResult RPC adapter.

Only the gateway serial loop calls this object. MQTT callbacks enqueue events.
The current firmware reports servo motion. The backend reconciles unverified drops.
"""
import json
import logging
import re
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from queue import Empty

LOG = logging.getLogger(__name__)
COMMAND_ID = re.compile(r"[A-Za-z0-9_-]{1,32}")
SLOTS = {"A01": 1, "A02": 2, "A03": 3}


class BackendDispense:
    def __init__(self, bridge, gateway, state_path, timeout=6, max_age=8):
        self.bridge, self.gateway = bridge, gateway
        self.timeout, self.max_age = timeout, max_age
        self.pending = None
        self.last_publish = 0
        state_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(state_path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS commands (
            machine TEXT NOT NULL, command_id TEXT NOT NULL, slot TEXT NOT NULL,
            request_id TEXT NOT NULL UNIQUE, stage TEXT NOT NULL,
            result TEXT, confirmed INTEGER NOT NULL DEFAULT 0,
            started REAL NOT NULL, PRIMARY KEY(machine, command_id))""")
        # Never repeat a potentially executed command after a process crash.
        self.db.execute("UPDATE commands SET stage='UNKNOWN' WHERE stage='STARTED'")
        # Keep legacy results for audit, but stop replaying unverified successes.
        self.db.execute("""UPDATE commands SET stage='UNKNOWN'
            WHERE stage='DONE' AND json_extract(result, '$.status')='SUCCESS'
            AND json_type(result, '$.drop_detected') IS NOT 'true'""")
        self.db.commit()

    @property
    def busy(self):
        return self.pending is not None

    def close(self):
        self.db.close()

    def row(self, command_id):
        return self.db.execute("SELECT * FROM commands WHERE machine=? AND command_id=?",
                               (self.bridge.machine, command_id)).fetchone()

    def ack(self, row):
        self.bridge.send("control/ack", {"command_id": row["command_id"],
                         "accepted": row["stage"] != "REJECTED"})

    def unknown(self, command_id, reason):
        self.db.execute("UPDATE commands SET stage='UNKNOWN' WHERE machine=? AND command_id=?",
                        (self.bridge.machine, command_id))
        self.db.commit()
        if self.pending and self.pending[0] == command_id:
            self.pending = None
        # Backend's existing result timeout produces UNKNOWN/REVIEW_REQUIRED.
        LOG.warning("Backend dispense %s outcome unknown: %s; will not resend", command_id, reason)

    def command(self, body):
        cid = body.get("command_id")
        if not isinstance(cid, str) or not COMMAND_ID.fullmatch(cid):
            return
        row = self.row(cid)
        if row:
            if row["slot"] != body.get("slot_code"):
                LOG.error("Conflicting duplicate command %s ignored", cid)
                return
            self.ack(row)
            if row["stage"] == "DONE" and row["result"]:
                self.bridge.send("control/result", json.loads(row["result"]))
            return
        reason = None
        try:
            issued = datetime.fromisoformat(body["issued_at"].replace("Z", "+00:00"))
            if issued.tzinfo is None:
                raise ValueError("timezone required")
            age = (datetime.now(timezone.utc) - issued).total_seconds()
            if not -5 <= age <= self.max_age:
                reason = "stale_command"
        except (KeyError, TypeError, ValueError, AttributeError):
            reason = "invalid_issued_at"
        slot = body.get("slot_code")
        tray = SLOTS.get(slot) if isinstance(slot, str) else None
        if type(body.get("schema_version", 1)) is not int or body.get("schema_version", 1) != 1 or tray is None:
            reason = "unsupported_command"
        g = self.gateway
        if self.pending is not None or g.pending is not None:
            reason = "busy"
        if (g.port is None or not g.telemetry or g.telemetry.get("slave_online") is not True
                or g.telemetry.get("demo") is not False or g.last_telemetry is None
                or time.monotonic() - g.last_telemetry >= 5):
            reason = "hardware_not_ready"
        request_id = uuid.uuid5(uuid.NAMESPACE_URL, self.bridge.machine + ":" + cid).hex
        self.db.execute("INSERT INTO commands VALUES (?,?,?,?,?,?,?,?)",
                        (self.bridge.machine, cid, str(body.get("slot_code", "")), request_id,
                         "REJECTED" if reason else "STARTED", None, 0, time.time()))
        self.db.commit()  # Reserve durably BEFORE touching hardware.
        self.ack(self.row(cid))
        if reason:
            LOG.warning("Backend dispense %s rejected before serial send: %s", cid, reason)
            return
        self.pending = (cid, time.monotonic() + self.timeout)
        command = {"type": "rpc", "request_id": request_id, "method": "paymentResult",
                   "params": {"order_id": cid, "tray_id": tray, "payment_status": "paid"}}
        LOG.info("Backend dispense %s -> serial paymentResult tray %s", cid, tray)
        if not g.write_serial(json.dumps(command)):
            self.unknown(cid, "serial_write_failed")

    def handle_result(self, frame):
        if frame.get("type") != "rpc_result" or not isinstance(frame.get("request_id"), str):
            return False
        row = self.db.execute("SELECT * FROM commands WHERE request_id=? AND machine=?",
                              (frame["request_id"], self.bridge.machine)).fetchone()
        if row is None:
            return False
        if row["stage"] not in {"STARTED", "UNKNOWN"}:
            return True
        result = frame.get("result")
        if not isinstance(result, dict):
            return True
        if result.get("ok") is True:
            if (result.get("order_id") != row["command_id"]
                    or type(result.get("tray_id")) is not int
                    or result["tray_id"] != SLOTS.get(row["slot"])):
                return True
            outcome = result.get("dispense_status")
            if outcome == "unknown":
                self.unknown(row["command_id"], "firmware_unknown")
                return True
            if outcome == "servo_cycle_completed":
                self.unknown(row["command_id"], "drop_not_verified")
                return True
            if outcome == "simulated_success":
                payload = {"status": "SIMULATED_SUCCESS"}
            elif outcome == "rejected":
                payload = {"status": "FAILED", "failure_reason": str(result.get("reason") or "DEVICE_REJECTED")[:255]}
            else:
                return True
        elif result.get("ok") is False and result.get("error") in {
                "slave_offline", "invalid_payment", "busy", "radio_unavailable"}:
            payload = {"status": "FAILED", "failure_reason": result["error"]}
        else:
            self.unknown(row["command_id"], "unrecognized_result")
            return True
        payload["command_id"] = row["command_id"]
        payload["duration_ms"] = max(0, int((time.time() - row["started"]) * 1000))
        self.db.execute("UPDATE commands SET stage='DONE', result=? WHERE machine=? AND command_id=?",
                        (json.dumps(payload), self.bridge.machine, row["command_id"]))
        self.db.commit()
        if self.pending and self.pending[0] == row["command_id"]:
            self.pending = None
        LOG.info("Backend dispense %s result %s", row["command_id"], payload["status"])
        self.bridge.send("control/result", payload)
        return True

    def tick(self):
        for _ in range(64):
            try:
                kind, body = self.bridge.events.get_nowait()
            except Empty:
                break
            if kind == "command":
                self.command(body)
            elif kind == "result_ack":
                self.db.execute("UPDATE commands SET confirmed=1 WHERE machine=? AND command_id=? AND stage='DONE'",
                                (self.bridge.machine, body.get("command_id")))
                self.db.commit()
        now = time.monotonic()
        if self.pending and (now >= self.pending[1] or self.gateway.port is None):
            self.unknown(self.pending[0], "timeout_or_serial_closed")
        if now - self.last_publish >= 2:
            self.last_publish = now
            rows = self.db.execute("SELECT result FROM commands WHERE machine=? AND stage='DONE' AND confirmed=0 LIMIT 32",
                                   (self.bridge.machine,)).fetchall()
            for row in rows:
                self.bridge.send("control/result", json.loads(row["result"]))
