
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pymongo.errors import DuplicateKeyError, PyMongoError

from database import (
    users_collection,
    matches_collection,
    balls_collection,
    predictions_collection,
    over_predictions_collection,
    chat_collection
)

from auth import require_admin


# =====================================
# ROUTER CONFIGURATION
# =====================================

router = APIRouter(
    prefix="/api/admin",
    tags=["Admin Panel"]
)


# =====================================
# CONSTANTS
# =====================================

ALLOWED_STATUSES = {
    "UPCOMING",
    "LIVE",
    "COMPLETED"
}

ALLOWED_MATCH_FIELDS = {
    "match_id",
    "team1",
    "team2",
    "venue",
    "status",
    "start_time"
}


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
# HELPER: MATCH QUERY
# =====================================

def match_query(match_id):

    return {
        "$or": [
            {"id": match_id},
            {"match_id": match_id}
        ]
    }


# =====================================
# HELPER: CLEAN MATCH DATA
# =====================================

def clean_match_data(match):

    if not match:
        return None

    match = dict(match)

    match.pop("_id", None)

    return match


# =====================================
# HELPER: VALIDATE MATCH DATA
# =====================================

def validate_match_data(data, creating=False):

    if not isinstance(data, dict):

        raise HTTPException(
            status_code=400,
            detail="Invalid match data."
        )

    cleaned = {
        key: value
        for key, value in data.items()
        if key in ALLOWED_MATCH_FIELDS
    }

    if creating:

        required_fields = [
            "match_id",
            "team1",
            "team2"
        ]

        for field in required_fields:

            if not str(cleaned.get(field, "")).strip():

                raise HTTPException(
                    status_code=400,
                    detail=f"{field} is required."
                )

    for field in ["match_id", "team1", "team2"]:

        if field in cleaned:

            value = str(cleaned[field]).strip()

            if not value:

                raise HTTPException(
                    status_code=400,
                    detail=f"{field} cannot be empty."
                )

            cleaned[field] = value

    if (
        "team1" in cleaned
        and "team2" in cleaned
        and cleaned["team1"].lower() == cleaned["team2"].lower()
    ):

        raise HTTPException(
            status_code=400,
            detail="Both teams cannot be the same."
        )

    if "status" in cleaned:

        status = str(cleaned["status"]).strip().upper()

        if status not in ALLOWED_STATUSES:

            raise HTTPException(
                status_code=400,
                detail="Invalid match status."
            )

        cleaned["status"] = status

    for field in ["venue", "start_time"]:

        if field in cleaned:

            cleaned[field] = str(
                cleaned[field] or ""
            ).strip()

    if not cleaned:

        raise HTTPException(
            status_code=400,
            detail="No valid match fields provided."
        )

    return cleaned


# =====================================
# ADMIN DASHBOARD
# =====================================

@router.get("/dashboard")
def admin_dashboard(
    admin=Depends(require_admin)
):

    try:

        statistics = {

            "total_users": users_collection.count_documents({}),

            "total_matches": matches_collection.count_documents({}),

            "live_matches": matches_collection.count_documents({
                "status": {
                    "$in": ["LIVE", "live"]
                }
            }),

            "upcoming_matches": matches_collection.count_documents({
                "status": {
                    "$in": ["UPCOMING", "upcoming"]
                }
            }),

            "completed_matches": matches_collection.count_documents({
                "status": {
                    "$in": ["COMPLETED", "completed"]
                }
            }),

            "total_predictions": predictions_collection.count_documents({}),

            "total_over_predictions": over_predictions_collection.count_documents({}),

            "scored_predictions": over_predictions_collection.count_documents({
                "scored": True
            }),

            "pending_predictions": over_predictions_collection.count_documents({
                "scored": {
                    "$ne": True
                }
            }),

            "total_chat_messages": chat_collection.count_documents({})
        }

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to load admin dashboard."
        )

    return {

        "success": True,

        "message": "Admin dashboard data loaded successfully.",

        "statistics": statistics,

        "admin": {
            "name": admin.get("name", ""),
            "email": admin.get("email", ""),
            "role": admin.get("role", "")
        }
    }


# =====================================
# GET ALL USERS
# =====================================

@router.get("/users")
def get_all_users(
    admin=Depends(require_admin)
):

    try:

        users = list(
            users_collection.find(
                {},
                {
                    "_id": 0,
                    "name": 1,
                    "email": 1,
                    "role": 1,
                    "created_at": 1
                }
            ).sort(
                "_id",
                -1
            ).limit(100)
        )

        total_users = users_collection.count_documents({})

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch users."
        )

    return {

        "success": True,

        "total_users": total_users,

        "users": users
    }


# =====================================
# GET ALL MATCHES
# =====================================

@router.get("/matches")
def get_all_matches(
    admin=Depends(require_admin)
):

    try:

        matches = list(
            matches_collection.find(
                {},
                {
                    "_id": 0
                }
            ).sort(
                "created_at",
                -1
            ).limit(100)
        )

        total_matches = matches_collection.count_documents({})

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch matches."
        )

    return {

        "success": True,

        "total_matches": total_matches,

        "matches": matches
    }


# =====================================
# CREATE NEW MATCH
# POST /api/admin/matches
# =====================================

@router.post("/matches", status_code=201)
def create_match(
    data: dict,
    admin=Depends(require_admin)
):

    match_data = validate_match_data(
        data,
        creating=True
    )

    match_id = match_data["match_id"]

    # Check both old and new match identifiers.

    try:

        existing_match = find_match(match_id)

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to check existing matches."
        )

    if existing_match:

        raise HTTPException(
            status_code=409,
            detail="Match ID already exists."
        )

    # Default values

    match_data.setdefault("venue", "")

    match_data.setdefault("status", "UPCOMING")

    match_data.setdefault("start_time", "")

    now = datetime.now(timezone.utc)

    match_data["created_at"] = now

    match_data["updated_at"] = now

    try:

        result = matches_collection.insert_one(
            match_data
        )

    except DuplicateKeyError:

        raise HTTPException(
            status_code=409,
            detail="Match ID already exists."
        )

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to create match."
        )

    match_data["_id"] = result.inserted_id

    return {

        "success": True,

        "message": "Match created successfully.",

        "match": clean_match_data(match_data)
    }


# =====================================
# UPDATE MATCH
# PUT /api/admin/matches/{match_id}
# =====================================

@router.put("/matches/{match_id}")
def update_match(
    match_id: str,
    data: dict,
    admin=Depends(require_admin)
):

    match_id = match_id.strip()

    if not match_id:

        raise HTTPException(
            status_code=400,
            detail="Match ID cannot be empty."
        )

    try:

        existing_match = find_match(match_id)

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch match."
        )

    if not existing_match:

        raise HTTPException(
            status_code=404,
            detail="Match not found."
        )

    update_data = validate_match_data(data)

    # Match ID cannot be changed.

    update_data.pop("match_id", None)

    if not update_data:

        raise HTTPException(
            status_code=400,
            detail="No valid fields provided for update."
        )

    # If only one team is updated, validate against the
    # other existing team as well.

    team1 = update_data.get(
        "team1",
        existing_match.get("team1")
    )

    team2 = update_data.get(
        "team2",
        existing_match.get("team2")
    )

    if (
        team1
        and team2
        and str(team1).lower() == str(team2).lower()
    ):

        raise HTTPException(
            status_code=400,
            detail="Both teams cannot be the same."
        )

    update_data["updated_at"] = datetime.now(timezone.utc)

    try:

        matches_collection.update_one(
            {
                "_id": existing_match["_id"]
            },
            {
                "$set": update_data
            }
        )

        updated_match = matches_collection.find_one(
            {
                "_id": existing_match["_id"]
            }
        )

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to update match."
        )

    return {

        "success": True,

        "message": "Match updated successfully.",

        "match": clean_match_data(updated_match)
    }


# =====================================
# DELETE MATCH
# DELETE /api/admin/matches/{match_id}
# =====================================

@router.delete("/matches/{match_id}")
def delete_match(
    match_id: str,
    admin=Depends(require_admin)
):

    match_id = match_id.strip()

    if not match_id:

        raise HTTPException(
            status_code=400,
            detail="Match ID cannot be empty."
        )

    try:

        existing_match = find_match(match_id)

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch match."
        )

    if not existing_match:

        raise HTTPException(
            status_code=404,
            detail="Match not found."
        )

    # Use both identifiers to remove legacy and current
    # records associated with this match.

    identifiers = list({
        str(value)
        for value in [
            existing_match.get("id"),
            existing_match.get("match_id"),
            match_id
        ]
        if value
    })

    related_query = {
        "match_id": {
            "$in": identifiers
        }
    }

    try:

        # Delete match first.

        matches_collection.delete_one({
            "_id": existing_match["_id"]
        })

        # Delete related match data.

        deleted_balls = balls_collection.delete_many(
            related_query
        )

        deleted_winner_predictions = predictions_collection.delete_many(
            related_query
        )

        deleted_over_predictions = over_predictions_collection.delete_many(
            related_query
        )

        deleted_chat = chat_collection.delete_many(
            related_query
        )

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail=(
                "Match deletion may be incomplete. "
                "Check related database records."
            )
        )

    return {

        "success": True,

        "message": "Match and its related data deleted successfully.",

        "match_id": match_id,

        "deleted_records": {

            "balls": deleted_balls.deleted_count,

            "winner_predictions": deleted_winner_predictions.deleted_count,

            "over_predictions": deleted_over_predictions.deleted_count,

            "chat_messages": deleted_chat.deleted_count
        }
    }


# =====================================
# GET WINNER PREDICTIONS
# =====================================

@router.get("/predictions")
def get_all_predictions(
    admin=Depends(require_admin)
):

    try:

        predictions = list(
            predictions_collection.find(
                {},
                {
                    "_id": 0
                }
            ).sort(
                "created_at",
                -1
            ).limit(100)
        )

        total = predictions_collection.count_documents({})

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch winner predictions."
        )

    return {

        "success": True,

        "total_predictions": total,

        "predictions": predictions
    }


# =====================================
# GET OVER PREDICTIONS
# =====================================

@router.get("/over-predictions")
def get_all_over_predictions(
    admin=Depends(require_admin)
):

    try:

        predictions = list(
            over_predictions_collection.find(
                {},
                {
                    "_id": 0
                }
            ).sort(
                [
                    ("innings", 1),
                    ("over", 1)
                ]
            ).limit(100)
        )

        total = over_predictions_collection.count_documents({})

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch over predictions."
        )

    return {

        "success": True,

        "total_over_predictions": total,

        "predictions": predictions
    }


# =====================================
# GET CHAT MESSAGES
# =====================================

@router.get("/chat")
def get_all_chat_messages(
    admin=Depends(require_admin)
):

    try:

        messages = list(
            chat_collection.find(
                {},
                {
                    "_id": 0
                }
            ).sort(
                "_id",
                -1
            ).limit(100)
        )

        total = chat_collection.count_documents({})

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch chat messages."
        )

    return {

        "success": True,

        "total_chat_messages": total,

        "messages": messages
    }
