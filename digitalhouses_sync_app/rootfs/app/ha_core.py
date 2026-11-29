"""DH Sync-specific lookups using the pinned common HA transport."""
from dh_lib_ha import CoreAPI as SharedCore, HAError, authenticate, command
from sync_engine import SyncError

class CoreAPI(SharedCore):
    def versions(self):
        results = {}
        for entity in ("sensor.dh_pve_agent_version", "sensor.dh_plex_agent_version"):
            try:
                state = self.state(entity).get("state")
                results[entity] = state if isinstance(state, str) else "unavailable"
            except HAError:
                results[entity] = "unavailable"
        return results

    def dashboard(self):
        import websocket
        try:
            sock = websocket.create_connection("ws://supervisor/core/websocket", timeout=15, enable_multithread=True)
            try:
                authenticate(sock, self._token)
                value = command(sock, 1, "lovelace/config", force=True, url_path="digital-houses", timeout=15)
                if not isinstance(value, dict):
                    raise SyncError("Invalid dashboard configuration")
                return value
            finally:
                sock.close()
        except (HAError, OSError, ValueError, websocket.WebSocketException) as exc:
            raise SyncError("Home Assistant WebSocket is unavailable") from exc
