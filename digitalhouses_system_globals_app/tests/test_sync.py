"""DH Lib Sync pilot: pinned source, unchanged wire contract and connection lifecycle."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from core import Engine, Store, GLOBAL
from discovery import SYNC, ID, AVAIL, sync
from runtime import TransportError
from service import Service

VERSION = "0.9.42"
EXPECTED = {"schema": 1, "product_id": ID, "type": "app", "version": VERSION,
            "repository": "https://github.com/DigitalHouses/home-assistant-apps",
            "product_path": ID}


class SyncContract(unittest.TestCase):
    def test_pinned_library_and_wire(self):
        app = Path(__file__).resolve().parents[1]
        lock = json.loads((app / "dh-lib-sync.lock.json").read_text())
        self.assertEqual(lock["tag"], "dh-lib-sync-v1.0.0")
        self.assertEqual(lock["commit"], "e1f351da2b266c62241b33dca2bc95c43578b095")
        self.assertEqual(lock["version"], "1.0.0")
        for name, digest in lock["files"].items():
            self.assertEqual(hashlib.sha256((app / "rootfs/app/dh_lib_sync" / name).read_bytes()).hexdigest(), digest)
        msg = sync(VERSION)
        self.assertEqual(msg.topic, "DigitalHouses/Global/digitalhouses_system_globals_app/sync")
        self.assertEqual(json.loads(msg.wire()), EXPECTED)
        self.assertEqual((msg.qos, msg.retain), (1, True))

    def test_failed_connection_and_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = Service(Engine(Store(Path(tmp) / "state.json")), VERSION, {"require_z2m": False})
            self.addCleanup(svc.executor.shutdown)
            with patch("service.Session") as factory:
                session = factory.return_value
                session.open.side_effect = TransportError("rejected")
                with self.assertRaises(TransportError):
                    svc.connect("test", 1883, None, None)
                session.publish.assert_not_called()
                session.open.side_effect = None
                sent = []
                def publish(messages):
                    for msg in messages:
                        sent.append(msg)
                        if msg.topic == SYNC:
                            raise TransportError("rejected announcement")
                session.publish.side_effect = publish
                with self.assertLogs(ID, level="WARNING") as logs:
                    svc.connect("test", 1883, None, None)
                self.assertTrue(any("DH Sync announcement failed" in x for x in logs.output))
                self.assertEqual(sum(m.topic == SYNC for m in sent), 1)
                self.assertTrue(any(m.topic == AVAIL and m.payload == "online" for m in sent))
                svc.command(GLOBAL + "/set", "on")
                self.assertEqual(svc.engine.state["night_mode"], "on")
                svc.disconnect(graceful=True)
                self.assertEqual(sum(m.topic == SYNC for m in sent), 1)
                with patch("service.sync", side_effect=ValueError("invalid metadata")):
                    with self.assertLogs(ID, level="WARNING"):
                        svc.connect("test", 1883, None, None)
                self.assertEqual(sum(m.topic == SYNC for m in sent), 1)
                self.assertEqual(sent[-1].payload, "online")
                svc.disconnect(graceful=True)


@unittest.skipUnless(os.environ.get("DH_TEST_MOSQUITTO"), "isolated broker binary not configured")
class SyncLive(unittest.TestCase):
    def test_connect_reconnect_and_retained_after_stop(self):
        import paho.mqtt.client as mqtt
        with tempfile.TemporaryDirectory() as tmp:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            broker = subprocess.Popen([os.environ["DH_TEST_MOSQUITTO"], "-p", str(port)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                deadline = time.monotonic() + 5
                while True:
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=.2):
                            break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(.05)
                svc = Service(Engine(Store(Path(tmp) / "state.json")), VERSION, {"require_z2m": False})
                self.addCleanup(svc.executor.shutdown)
                def subscriber():
                    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
                    messages = []
                    ready = []
                    client.on_message = lambda c,u,m: messages.append((json.loads(m.payload),m.qos,m.retain))
                    client.on_subscribe = lambda *args: ready.append(True)
                    client.connect("127.0.0.1", port)
                    client.subscribe(SYNC, options=mqtt.SubscribeOptions(qos=1, retainAsPublished=True))
                    until = time.monotonic() + 5
                    while not ready and time.monotonic() < until:
                        client.loop(.05)
                    self.assertTrue(ready)
                    return client,messages
                def collect(client,messages,n):
                    until = time.monotonic() + 5
                    while len(messages) < n and time.monotonic() < until:
                        client.loop(.05)
                    until = time.monotonic() + .3
                    while time.monotonic() < until:
                        client.loop(.05)
                    self.assertEqual(messages, [(EXPECTED,1,True)] * n)
                actor, messages = subscriber()
                try:
                    svc.connect("127.0.0.1", port, None, None)
                    collect(actor,messages,1)
                    svc.disconnect(graceful=False)
                    svc.connect("127.0.0.1", port, None, None)
                    collect(actor,messages,2)
                    svc.disconnect(graceful=True)
                    collect(actor,messages,2)
                    late, retained = subscriber()
                    try:
                        collect(late,retained,1)
                    finally:
                        late.disconnect()
                finally:
                    svc.disconnect(graceful=True)
                    actor.disconnect()
            finally:
                broker.terminate()
                broker.wait(timeout=5)
