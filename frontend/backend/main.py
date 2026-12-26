
import asyncio
from contextlib import asynccontextmanager

from fastapi import (
    FastAPI,
    WebSocket,
    WebSocketDisconnect,
    Query,
    HTTPException
)

from fastapi.middleware.cors import CORSMiddleware

from pymongo.errors import PyMongoError

from database import (
    client,
    matches_collection,
    balls_collection
)

from simulator import simulate_balls
from websocket_manager import manager

from auth import router as auth_router
from predictions import router as predictions_router
from leaderboard import router as leaderboard_router
from chat import router as chat_router
from ask import router as ask_router
from admin import router as admin_router
from over_predictions import router as over_predictions_router


# =====================================
# CONFIGURATION
# =====================================

PROJECT_NAME = "Krikbuzz Live"

VERSION = "1.2.0"

DEMO_MATCH_ID = "demo"


# =====================================
# DEMO MATCH INITIALIZATION
# =====================================

demo_match = {

    "id": DEMO_MATCH_ID,

    "match_id": DEMO_MATCH_ID,

    "team1": "India",

    "team2": "Australia",

    "score": "0/0",

    "overs": "0.0",

    "run_rate": 0,

    "current_innings": 1,

    "status": "LIVE",

    "created_at": None,

    "updated_at": None
}


def initialize_demo_match():

    existing = matches_collection.find_one({
        "$or": [
            {"id": DEMO_MATCH_ID},
            {"match_id": DEMO_MATCH_ID}
        ]
    })

    if not existing:

        now = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        )

        new_match = dict(demo_match)

        new_match["created_at"] = now

        new_match["updated_at"] = now

        matches_collection.insert_one(new_match)

        print("Demo match created successfully!")

    else:

        update_fields = {}

        if not existing.get("id"):

            update_fields["id"] = DEMO_MATCH_ID

        if not existing.get("match_id"):

            update_fields["match_id"] = DEMO_MATCH_ID

        if update_fields:

            matches_collection.update_one(
                {"_id": existing["_id"]},
                {
                    "$set": update_fields
                }
            )

        print("Demo match already exists!")


# =====================================
# MIGRATE OLD MATCH IDS
# =====================================

def migrate_match_ids():

    old_matches = matches_collection.find({
        "id": {
            "$exists": True
        },
        "match_id": {
            "$exists": False
        }
    })

    migrated_count = 0

    for match in old_matches:

        matches_collection.update_one(
            {
                "_id": match["_id"]
            },
            {
                "$set": {
                    "match_id": str(match["id"])
                }
            }
        )

        migrated_count += 1

    print(
        f"Match ID migration completed: {migrated_count}"
    )


# =====================================
# APPLICATION LIFESPAN
# =====================================

@asynccontextmanager
async def lifespan(app: FastAPI):

    print(f"{PROJECT_NAME} API starting...")

    simulator_task = None

    app.state.database_available = False

    try:

        # Check MongoDB connection

        client.admin.command("ping")

        app.state.database_available = True

        print("MongoDB connection successful!")

        # Migrate old match IDs

        migrate_match_ids()

        # Initialize demo match

        initialize_demo_match()

        # Start cricket simulator

        simulator_task = asyncio.create_task(
            simulate_balls()
        )

        print("Cricket simulator started!")

    except Exception as error:

        app.state.database_available = False

        print(
            "Application startup initialization error:",
            repr(error)
        )

    try:

        yield

    finally:

        print("Shutting down Krikbuzz Live API...")

        if simulator_task:

            simulator_task.cancel()

            try:

                await simulator_task

            except asyncio.CancelledError:

                print("Simulator stopped successfully.")

            except Exception as error:

                print(
                    "Simulator shutdown error:",
                    repr(error)
                )

        print("Krikbuzz Live API stopped.")


# =====================================
# FASTAPI APPLICATION
# =====================================

app = FastAPI(

    title="Krikbuzz Live API",

    description=(
        "Real-time Cricket Match Centre "
        "with AI commentary, predictions and live updates."
    ),

    version=VERSION,

    lifespan=lifespan
)


# =====================================
# CORS CONFIGURATION
# =====================================

app.add_middleware(

    CORSMiddleware,

    allow_origins=[

        "http://localhost:5173",

        "http://127.0.0.1:5173"

    ],

    allow_credentials=True,

    allow_methods=["*"],

    allow_headers=["*"]
)


# =====================================
# REGISTER ROUTERS
# =====================================

app.include_router(auth_router)

app.include_router(predictions_router)

app.include_router(leaderboard_router)

app.include_router(chat_router)

app.include_router(ask_router)

app.include_router(admin_router)

app.include_router(over_predictions_router)


# =====================================
# HEALTH API
# =====================================

@app.get("/api/health")
def health():

    try:

        client.admin.command("ping")

        return {

            "success": True,

            "status": "ok",

            "database": "connected",

            "project": PROJECT_NAME,

            "version": VERSION
        }

    except PyMongoError:

        raise HTTPException(

            status_code=503,

            detail={
                "success": False,
                "status": "database_unavailable",
                "project": PROJECT_NAME
            }
        )


# =====================================
# HELPER: GET MATCH
# =====================================

def find_match(match_id):

    return matches_collection.find_one({

        "$or": [

            {"id": match_id},

            {"match_id": match_id}

        ]

    })


# =====================================
# HELPER: MATCH IDENTIFIERS
# =====================================

def get_match_identifiers(match):

    identifiers = {

        str(value)

        for value in [

            match.get("id"),

            match.get("match_id")

        ]

        if value is not None

    }

    return list(identifiers)


# =====================================
# HELPER: BALL SEQUENCE
# =====================================

def get_ball_sequence(ball):

    try:

        return int(
            ball.get(
                "seq",
                ball.get("ball_number", 0)
            )
        )

    except (ValueError, TypeError):

        return 0


# =====================================
# ALL MATCHES API
# =====================================

@app.get("/api/matches")
def get_all_matches():

    try:

        matches = list(
            matches_collection.find(
                {},
                {
                    "_id": 0
                }
            ).sort(
                "_id",
                -1
            ).limit(200)
        )

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch matches."
        )

    for match in matches:

        if "match_id" not in match and "id" in match:

            match["match_id"] = match["id"]

        if "id" not in match and "match_id" in match:

            match["id"] = match["match_id"]

    return {

        "success": True,

        "total_matches": len(matches),

        "matches": matches
    }


# =====================================
# SINGLE MATCH API
# =====================================

@app.get("/api/matches/{match_id}")
def get_match(match_id: str):

    try:

        match = find_match(match_id)

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch match."
        )

    if not match:

        raise HTTPException(
            status_code=404,
            detail="Match not found."
        )

    match.pop("_id", None)

    if "match_id" not in match:

        match["match_id"] = match.get("id")

    if "id" not in match:

        match["id"] = match.get("match_id")

    return match


# =====================================
# BALL HISTORY API
# =====================================

@app.get("/api/matches/{match_id}/balls")
def get_match_balls(

    match_id: str,

    since: int = Query(
        default=0,
        ge=0
    )

):

    try:

        match = find_match(match_id)

        if not match:

            raise HTTPException(
                status_code=404,
                detail="Match not found."
            )

        identifiers = get_match_identifiers(match)

        stored_balls = list(
            balls_collection.find(
                {
                    "match_id": {
                        "$in": identifiers
                    }
                },
                {
                    "_id": 0
                }
            )
        )

    except HTTPException:

        raise

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch ball history."
        )

    missed_balls = []

    for ball in stored_balls:

        ball_seq = get_ball_sequence(ball)

        if ball_seq > since:

            ball["seq"] = ball_seq

            missed_balls.append(ball)

    missed_balls.sort(
        key=lambda item: item["seq"]
    )

    return {

        "success": True,

        "match_id": match_id,

        "since": since,

        "total_balls": len(missed_balls),

        "balls": missed_balls
    }


# =====================================
# WEBSOCKET RECONNECTION
# /ws?matchId=demo&since=0
# =====================================

@app.websocket("/ws")
async def websocket_endpoint(

    websocket: WebSocket,

    matchId: str = "demo",

    since: int = Query(
        default=0,
        ge=0
    )

):

    matchId = matchId.strip()

    if not matchId:

        await websocket.close(
            code=1008,
            reason="Invalid match ID"
        )

        return

    connected = False

    try:

        # Check match before connecting

        match = find_match(matchId)

        if not match:

            await websocket.close(
                code=1008,
                reason="Match not found"
            )

            return

        # Connect and replay missed balls

        await manager.connect(

            websocket=websocket,

            match_id=matchId,

            since=since

        )

        connected = True

        print(
            f"WebSocket connected: {matchId}"
        )

        # Keep connection alive

        while True:

            await websocket.receive_text()

    except WebSocketDisconnect:

        print(
            f"WebSocket disconnected: {matchId}"
        )

    except Exception as error:

        print(
            "WebSocket Error:",
            repr(error)
        )

    finally:

        if connected:

            manager.disconnect(
                websocket,
                matchId
            )


# =====================================
# HOME API
# =====================================

@app.get("/")
def home():

    return {

        "success": True,

        "message": "Welcome to Krikbuzz Live API",

        "project": PROJECT_NAME,

        "version": VERSION,

        "documentation": "/docs"
    }
