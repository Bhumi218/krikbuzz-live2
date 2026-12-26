
import asyncio
import json
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from pymongo.errors import PyMongoError

from database import (
    chat_collection,
    matches_collection
)

from auth import get_current_user
from websocket_manager import manager
from ai_service import moderate_chat_message


# =====================================
# ROUTER CONFIGURATION
# =====================================

router = APIRouter(
    prefix="/api/chat",
    tags=["Fan Chat"]
)


# =====================================
# CONFIGURATION
# =====================================

MAX_MESSAGES = 5
TIME_WINDOW = 10
MAX_RETRIES = 2


# =====================================
# REQUEST MODEL
# =====================================

class ChatMessageRequest(BaseModel):

    match_id: str = "demo"

    message: str = Field(
        min_length=1,
        max_length=500
    )


# =====================================
# JSON SAFE SERIALIZER
# =====================================

def make_json_safe(data):

    return json.loads(
        json.dumps(data, default=str)
    )


# =====================================
# HELPER: FIND MATCH
# =====================================

def find_match(match_id):

    return matches_collection.find_one({
        "$or": [
            {"id": match_id},
            {"match_id": match_id}
        ]
    })


# =====================================
# RATE LIMITING
# =====================================

def check_rate_limit(user_id):

    cutoff_time = (
        datetime.now(timezone.utc)
        - timedelta(seconds=TIME_WINDOW)
    ).isoformat()

    recent_messages = chat_collection.count_documents({

        "user_id": user_id,

        "created_at": {
            "$gte": cutoff_time
        }

    })

    if recent_messages >= MAX_MESSAGES:

        raise HTTPException(
            status_code=429,
            detail="Maximum 5 messages allowed in 10 seconds."
        )


# =====================================
# AI MODERATION WITH RETRY
# =====================================

async def moderate_with_retry(message: str):

    for attempt in range(MAX_RETRIES):

        try:

            result = await asyncio.to_thread(
                moderate_chat_message,
                message
            )

            return bool(result)

        except Exception as error:

            error_text = repr(error).upper()

            temporary_error = (
                "503" in error_text
                or "UNAVAILABLE" in error_text
                or "429" in error_text
                or "RESOURCE_EXHAUSTED" in error_text
                or "TIMEOUT" in error_text
            )

            print(
                f"Gemini moderation attempt {attempt + 1} failed:",
                repr(error)
            )

            if not temporary_error:
                raise

            if attempt < MAX_RETRIES - 1:
                await asyncio.sleep(2)

    raise RuntimeError(
        "Gemini moderation unavailable after retries."
    )


# =====================================
# GET CHAT MESSAGES
# =====================================

@router.get("/")
def get_messages(match_id: str = "demo"):

    match_id = match_id.strip()

    match = find_match(match_id)

    if not match:

        raise HTTPException(
            status_code=404,
            detail="Match not found"
        )

    messages = list(
        chat_collection.find(
            {
                "match_id": match_id
            },
            {
                "_id": 0
            }
        )
        .sort("created_at", -1)
        .limit(50)
    )

    messages.reverse()

    safe_messages = make_json_safe(messages)

    return JSONResponse(
        content=safe_messages
    )


# =====================================
# SEND CHAT MESSAGE
# =====================================

@router.post("/")
async def send_message(
    data: ChatMessageRequest,
    user=Depends(get_current_user)
):

    match_id = data.match_id.strip()
    message_text = data.message.strip()

    # Validate message

    if not message_text:

        raise HTTPException(
            status_code=422,
            detail="Message cannot be empty."
        )

    if len(message_text) > 500:

        raise HTTPException(
            status_code=422,
            detail="Message cannot exceed 500 characters."
        )

    # Check match

    match = find_match(match_id)

    if not match:

        raise HTTPException(
            status_code=404,
            detail="Match not found"
        )

    user_id = str(user["_id"])

    # Check rate limit

    check_rate_limit(user_id)

    # =================================
    # GEMINI AI MODERATION
    # =================================

    try:

        is_allowed = await moderate_with_retry(
            message_text
        )

    except Exception as error:

        print(
            "GEMINI MODERATION FINAL ERROR:",
            repr(error)
        )

        raise HTTPException(
            status_code=503,
            detail="AI moderation is temporarily unavailable. Please try again later."
        )

    if not is_allowed:

        raise HTTPException(
            status_code=422,
            detail="Message blocked by AI moderation."
        )

    # =================================
    # CREATE CHAT MESSAGE
    # =================================

    created_at = datetime.now(timezone.utc).isoformat()

    chat_message = {

        "match_id": match_id,

        "user_id": user_id,

        "user_name": str(user.get("name", "Unknown")),

        "user_role": str(user.get("role", "user")),

        "message": message_text,

        "created_at": created_at
    }

    # =================================
    # SAVE IN MONGODB
    # =================================

    try:

        result = chat_collection.insert_one(
            chat_message.copy()
        )

        chat_message["id"] = str(result.inserted_id)

    except PyMongoError as error:

        print(
            "CHAT DATABASE ERROR:",
            repr(error)
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to save chat message."
        )

    # =================================
    # CONVERT TO JSON SAFE DATA
    # =================================

    safe_chat_message = make_json_safe(
        chat_message
    )

    # =================================
    # WEBSOCKET BROADCAST
    # =================================

    try:

        websocket_event = make_json_safe({
            "type": "chat_message",
            "message": safe_chat_message
        })

        await manager.broadcast(
            match_id,
            websocket_event
        )

    except Exception as error:

        print(
            "CHAT WEBSOCKET BROADCAST ERROR:",
            repr(error)
        )

    # =================================
    # RESPONSE
    # =================================

    response_data = {
        "message": "Chat message sent successfully!",
        "chat": safe_chat_message
    }

    return JSONResponse(
        content=make_json_safe(response_data)
    )
