
import asyncio
import json

from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect

from database import balls_collection


# =====================================
# CONNECTION MANAGER
# =====================================

class ConnectionManager:

    def __init__(self):
        self.active_connections = {}
        self.connection_last_seq = {}
        self.match_locks = {}

    # =================================
    # MATCH LOCK
    # =================================

    def get_lock(self, match_id):

        if match_id not in self.match_locks:
            self.match_locks[match_id] = asyncio.Lock()

        return self.match_locks[match_id]

    # =================================
    # GET BALL SEQUENCE
    # =================================

    def get_ball_seq(self, ball):

        try:
            return int(
                ball.get("seq", ball.get("ball_number", 0))
            )
        except (TypeError, ValueError):
            return 0

    # =================================
    # SEND MESSAGE
    # =================================

    async def send_message(self, websocket, message):

        await websocket.send_text(
            json.dumps(
                message,
                default=str,
                ensure_ascii=False
            )
        )

    # =================================
    # CONNECT WEBSOCKET
    # =================================

    async def connect(
        self,
        websocket: WebSocket,
        match_id: str,
        since: int = 0
    ):

        await websocket.accept()

        lock = self.get_lock(match_id)

        async with lock:

            self.active_connections.setdefault(
                match_id, []
            )

            if websocket not in self.active_connections[match_id]:
                self.active_connections[match_id].append(websocket)

            try:
                since = max(0, int(since))
            except (TypeError, ValueError):
                since = 0

            self.connection_last_seq[websocket] = since

            print(
                f"WebSocket connected: {match_id} | "
                f"Since: {since}"
            )

            try:

                # =============================
                # FETCH MISSED BALLS
                # =============================

                missed_balls = list(
                    balls_collection.find(
                        {"match_id": match_id},
                        {"_id": 0}
                    )
                )

                # Support old records without seq
                missed_balls.sort(
                    key=self.get_ball_seq
                )

                replay_count = 0

                # =============================
                # REPLAY MISSED BALLS
                # =============================

                for ball in missed_balls:

                    seq = self.get_ball_seq(ball)

                    if seq <= self.connection_last_seq[websocket]:
                        continue

                    ball["seq"] = seq

                    await self.send_message(
                        websocket,
                        {
                            "type": "ball",
                            "match_id": match_id,
                            "seq": seq,
                            "ball": ball
                        }
                    )

                    self.connection_last_seq[websocket] = seq
                    replay_count += 1

                # =============================
                # REPLAY COMPLETE
                # =============================

                await self.send_message(
                    websocket,
                    {
                        "type": "replay_complete",
                        "match_id": match_id,
                        "last_seq": self.connection_last_seq[websocket],
                        "replayed_balls": replay_count
                    }
                )

                print(
                    f"Replay completed: {match_id} | "
                    f"{replay_count} balls"
                )

            except Exception:

                self.remove_connection(
                    websocket,
                    match_id
                )

                raise

    # =================================
    # REMOVE CONNECTION
    # =================================

    def remove_connection(
        self,
        websocket,
        match_id
    ):

        connections = self.active_connections.get(
            match_id, []
        )

        if websocket in connections:
            connections.remove(websocket)

        if not connections:
            self.active_connections.pop(
                match_id, None
            )

        self.connection_last_seq.pop(
            websocket, None
        )

        print(
            f"WebSocket disconnected: {match_id}"
        )

    # =================================
    # DISCONNECT
    # =================================

    def disconnect(
        self,
        websocket,
        match_id
    ):

        self.remove_connection(
            websocket,
            match_id
        )

    # =================================
    # BROADCAST MESSAGE
    # =================================

    async def broadcast(
        self,
        match_id: str,
        message: dict
    ):

        lock = self.get_lock(match_id)

        async with lock:

            connections = self.active_connections.get(
                match_id, []
            ).copy()

            ball = message.get("ball") or {}

            raw_seq = message.get("seq")

            if raw_seq is None and ball:
                raw_seq = self.get_ball_seq(ball)

            try:
                seq = int(raw_seq) if raw_seq is not None else None
            except (TypeError, ValueError):
                seq = None

            disconnected = []

            for connection in connections:

                try:

                    # =========================
                    # DUPLICATE PREVENTION
                    # =========================

                    if seq is not None:

                        last_seq = self.connection_last_seq.get(
                            connection, 0
                        )

                        if seq <= last_seq:
                            continue

                    # =========================
                    # SEND MESSAGE
                    # =========================

                    await self.send_message(
                        connection,
                        message
                    )

                    if seq is not None:
                        self.connection_last_seq[connection] = seq

                except (
                    WebSocketDisconnect,
                    RuntimeError,
                    ConnectionError
                ) as error:

                    print(
                        "WebSocket disconnected during broadcast:",
                        repr(error)
                    )

                    disconnected.append(connection)

                except Exception as error:

                    print(
                        "WebSocket broadcast error:",
                        repr(error)
                    )

                    disconnected.append(connection)

            # =============================
            # CLEANUP
            # =============================

            for connection in disconnected:

                self.remove_connection(
                    connection,
                    match_id
                )


# =====================================
# GLOBAL MANAGER
# =====================================

manager = ConnectionManager()
