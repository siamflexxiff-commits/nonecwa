"""
Discord Voice Channel Joiner
Uses a Discord token to join a specified voice channel.

WARNING: Using user tokens (selfbotting) violates Discord's ToS.
         Use a bot token with proper permissions if possible.
"""

import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
import json
import time
import threading
import websocket
from websocket._app import WebSocketApp
import requests

# ─────────────────────────────────────────────
#  CONFIG  — edit these
# ─────────────────────────────────────────────
TOKEN      = "MTQ2NDYyODE5NzA1OTcyNzYxNQ.GdVdPU.tmLBD_pnHQnvgqxgwdHOS4cLxw5QPg02At4iXI"        # your discord token
GUILD_ID   = "1254357502246780980"   # server (guild) id
CHANNEL_ID = "1498959092188844134"    # voice channel id
# ─────────────────────────────────────────────

GATEWAY_URL = "wss://gateway.discord.gg/?v=10&encoding=json"
API_BASE    = "https://discord.com/api/v10"

HEADERS = {
    "Authorization": TOKEN,
    "Content-Type":  "application/json",
    "User-Agent":    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}


def get_self_user():
    """Fetch info about the token's owner."""
    r = requests.get(f"{API_BASE}/users/@me", headers=HEADERS)
    if r.status_code == 200:
        user = r.json()
        print(f"[+] Logged in as: {user['username']}#{user['discriminator']} (ID: {user['id']})")
        return user
    else:
        print(f"[!] Failed to fetch user info — HTTP {r.status_code}: {r.text}")
        return None


class VCJoiner:
    def __init__(self, token: str, guild_id: str, channel_id: str):
        self.token      = token
        self.guild_id   = guild_id
        self.channel_id = channel_id
        self.ws         = None
        self.session_id = None
        self.heartbeat_interval = None
        self._stop      = threading.Event()

    # ── WebSocket helpers ──────────────────────────────────────────────

    def _send(self, payload: dict):
        data = json.dumps(payload)
        self.ws.send(data)

    def _heartbeat_loop(self, interval_ms: float):
        interval = interval_ms / 1000
        while not self._stop.is_set():
            time.sleep(interval)
            if self.ws:
                self._send({"op": 1, "d": None})
                print("[HB] Heartbeat sent")

    # ── Gateway opcodes ────────────────────────────────────────────────

    def _identify(self):
        payload = {
            "op": 2,
            "d": {
                "token":      self.token,
                "properties": {
                    "$os":      "windows",
                    "$browser": "chrome",
                    "$device":  "pc"
                },
                "presence": {
                    "status": "online",
                    "afk":    False
                }
            }
        }
        self._send(payload)
        print("[+] IDENTIFY sent")

    def _voice_state_update(self):
        """Tell Discord to join the specified voice channel."""
        payload = {
            "op": 4,
            "d": {
                "guild_id":   self.guild_id,
                "channel_id": self.channel_id,
                "self_mute":  True,
                "self_deaf":  False
            }
        }
        self._send(payload)
        print(f"[+] Voice State Update sent -> channel {self.channel_id} (mic muted)")

    # ── Message handler ────────────────────────────────────────────────

    def _on_message(self, ws, raw):
        msg = json.loads(raw)
        op  = msg.get("op")
        t   = msg.get("t")
        d   = msg.get("d", {})

        # Op 10 — Hello (initial handshake)
        if op == 10:
            self.heartbeat_interval = d["heartbeat_interval"]
            print(f"[*] Hello received — heartbeat every {self.heartbeat_interval} ms")
            # Start heartbeat thread
            hb = threading.Thread(
                target=self._heartbeat_loop,
                args=(self.heartbeat_interval,),
                daemon=True
            )
            hb.start()
            self._identify()

        # Op 11 — Heartbeat ACK
        elif op == 11:
            print("[HB] Heartbeat ACK")

        # Op 0 — Dispatch events
        elif op == 0:
            if t == "READY":
                self.session_id = d.get("session_id")
                user = d.get("user", {})
                print(f"[+] READY — session {self.session_id}")
                # Now request to join VC
                self._voice_state_update()

            elif t == "VOICE_STATE_UPDATE":
                user_id = d.get("user_id", "")
                ch      = d.get("channel_id")
                if ch == self.channel_id:
                    print(f"[OK] Joined voice channel successfully! (user_id={user_id})")
                else:
                    print(f"[~] Voice state update for user {user_id} — channel {ch}")

            elif t == "VOICE_SERVER_UPDATE":
                endpoint = d.get("endpoint")
                print(f"[*] Voice server: {endpoint}")

    def _on_error(self, ws, error):
        print(f"[!] WebSocket error: {error}")

    def _on_close(self, ws, code, msg):
        self._stop.set()
        print(f"[!] WebSocket closed — code={code}, reason={msg}")

    def _on_open(self, ws):
        print("[*] Gateway connection opened")

    # ── Public API ─────────────────────────────────────────────────────

    def connect(self):
        self.ws = WebSocketApp(
            GATEWAY_URL,
            on_open    = self._on_open,
            on_message = self._on_message,
            on_error   = self._on_error,
            on_close   = self._on_close,
            header     = [f"Authorization: {self.token}"]
        )
        print(f"[*] Connecting to Discord Gateway...")
        self.ws.run_forever(ping_interval=0)

    def disconnect(self):
        """Leave the voice channel and close the socket."""
        if self.ws:
            # Send null channel_id to leave VC
            self._send({
                "op": 4,
                "d": {
                    "guild_id":   self.guild_id,
                    "channel_id": None,
                    "self_mute":  False,
                    "self_deaf":  False
                }
            })
            print("[*] Left voice channel")
            self._stop.set()
            self.ws.close()


# ── Entry point ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 50)
    print("  Discord VC Joiner")
    print("=" * 50)

    if TOKEN == "YOUR_TOKEN_HERE":
        print("[!] Please set your TOKEN, GUILD_ID and CHANNEL_ID at the top of the file.")
        exit(1)

    user = get_self_user()
    if not user:
        print("[!] Invalid token — exiting.")
        exit(1)

    joiner = VCJoiner(TOKEN, GUILD_ID, CHANNEL_ID)
    try:
        joiner.connect()   # blocks until disconnected
    except KeyboardInterrupt:
        print("\n[*] Ctrl+C detected — disconnecting...")
        joiner.disconnect()
