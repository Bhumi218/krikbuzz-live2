
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from database import matches_collection
from auth import require_admin


router = APIRouter(
    prefix="/api/admin",
    tags=["Admin Match Management"]
)


# =====================================
# MATCH MODEL
# =====================================

class MatchCreate(BaseModel):

    match_id: str = Field(
        min_length=1,
        max_length=100
    )

    team1: str = Field(
        min_length=1,
        max_length=100
    )

    team2: str = Field(
        min_length=1,
        max_length=100
    )

    venue: str = ""

    status: str = "UPCOMING"

    start_time: str = ""


class MatchUpdate(BaseModel):

    team1: str | None = None
    team2: str | None = None
    venue: str | None = None
    status: str | None = None
    start_time: str | None = None


# =====================================
# HELPERS
# =====================================

VALID_STATUSES = {
    "UPCOMING",
    "LIVE",
    "COMPLETED"
}


def find_match(match_id):

    return matches_collection.find_one({
        "$or": [
            {"id": match_id},
            {"match_id": match_id}
        ]
    })


def validate_status(status):

    status = status.upper().strip()

    if status not in VALID_STATUSES:

        raise HTTPException(
            status_code=400,
            detail="Status must be UPCOMING, LIVE or COMPLETED"
        )

    return status


# =====================================
# CREATE MATCH
# POST /api/admin/matches
# =====================================

@router.post("/matches", status_code=201)
def create_match(
    match: MatchCreate,
    admin=Depends(require_admin)
):

    match_id = match.match_id.strip()

    team1 = match.team1.strip()
    team2 = match.team2.strip()

    if not team1 or not team2:

        raise HTTPException(
            status_code=400,
            detail="Team names cannot be empty"
        )

    if team1.lower() == team2.lower():

        raise HTTPException(
            status_code=400,
            detail="Both teams cannot be the same"
        )

    if find_match(match_id):

        raise HTTPException(
            status_code=409,
            detail="Match ID already exists"
        )

    status = validate_status(match.status)

    now = datetime.now(timezone.utc)

    match_data = {
        "id": match_id,
        "match_id": match_id,

        "team1": team1,
        "team2": team2,

        "venue": match.venue.strip(),

        "status": status,

        "start_time": match.start_time.strip(),

        "score": "0/0",
        "overs": "0.0",
        "run_rate": 0,

        "innings": 1,

        "created_at": now.isoformat(),
        "updated_at": now.isoformat()
    }

    result = matches_collection.insert_one(
        match_data
    )

    return {
        "success": True,
        "message": "Match created successfully",
        "match_id": match_id,
        "inserted_id": str(result.inserted_id)
    }


# =====================================
# GET ALL MATCHES
# GET /api/admin/matches
# =====================================

@router.get("/matches")
def get_admin_matches(
    admin=Depends(require_admin)
):

    matches = list(
        matches_collection.find(
            {},
            {"_id": 0}
        ).sort("created_at", -1).limit(200)
    )

    for match in matches:

        if "match_id" not in match:
            match["match_id"] = match.get("id", "")

        if "id" not in match:
            match["id"] = match.get("match_id", "")

    return {
        "total_matches": len(matches),
        "matches": matches
    }


# =====================================
# GET SINGLE MATCH
# GET /api/admin/matches/{match_id}
# =====================================

@router.get("/matches/{match_id}")
def get_single_match(
    match_id: str,
    admin=Depends(require_admin)
):

    match = find_match(match_id)

    if not match:

        raise HTTPException(
            status_code=404,
            detail="Match not found"
        )

    match["_id"] = str(match["_id"])

    return match


# =====================================
# UPDATE MATCH
# PUT /api/admin/matches/{match_id}
# =====================================

@router.put("/matches/{match_id}")
def update_match(
    match_id: str,
    match: MatchUpdate,
    admin=Depends(require_admin)
):

    existing = find_match(match_id)

    if not existing:

        raise HTTPException(
            status_code=404,
            detail="Match not found"
        )

    update_data = match.model_dump(
        exclude_unset=True
    )

    if not update_data:

        raise HTTPException(
            status_code=400,
            detail="No update data provided"
        )

    if "team1" in update_data:

        update_data["team1"] = (
            update_data["team1"] or ""
        ).strip()

        if not update_data["team1"]:

            raise HTTPException(
                status_code=400,
                detail="Team 1 cannot be empty"
            )

    if "team2" in update_data:

        update_data["team2"] = (
            update_data["team2"] or ""
        ).strip()

        if not update_data["team2"]:

            raise HTTPException(
                status_code=400,
                detail="Team 2 cannot be empty"
            )

    final_team1 = update_data.get(
        "team1",
        existing.get("team1", "")
    )

    final_team2 = update_data.get(
        "team2",
        existing.get("team2", "")
    )

    if final_team1.lower() == final_team2.lower():

        raise HTTPException(
            status_code=400,
            detail="Both teams cannot be the same"
        )

    if "status" in update_data:

        update_data["status"] = validate_status(
            update_data["status"]
        )

    for field in ["venue", "start_time"]:

        if field in update_data:
            update_data[field] = (
                update_data[field] or ""
            ).strip()

    update_data["updated_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    matches_collection.update_one(
        {"_id": existing["_id"]},
        {
            "$set": update_data
        }
    )

    return {
        "success": True,
        "message": "Match updated successfully",
        "match_id": match_id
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

    existing = find_match(match_id)

    if not existing:

        raise HTTPException(
            status_code=404,
            detail="Match not found"
        )

    matches_collection.delete_one({
        "_id": existing["_id"]
    })

    return {
        "success": True,
        "message": "Match deleted successfully",
        "match_id": match_id
    }
