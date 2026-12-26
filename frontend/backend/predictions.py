
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError, PyMongoError

from database import (
    matches_collection,
    predictions_collection
)

from auth import get_current_user, require_admin


# =====================================
# ROUTER CONFIGURATION
# =====================================

router = APIRouter(
    prefix="/api/predictions",
    tags=["Predictions"]
)

POINTS_FOR_CORRECT_PREDICTION = 10


# =====================================
# REQUEST MODELS
# =====================================

class PredictionRequest(BaseModel):

    match_id: str = Field(
        default="demo",
        min_length=1,
        max_length=100
    )

    predicted_winner: str = Field(
        min_length=1,
        max_length=100
    )


class MatchResultRequest(BaseModel):

    match_id: str = Field(
        default="demo",
        min_length=1,
        max_length=100
    )

    winner: str = Field(
        min_length=1,
        max_length=100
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
# HELPER: VALIDATE MATCH TEAMS
# =====================================

def get_match_teams(match):

    team1 = match.get("team1")
    team2 = match.get("team2")

    if not team1 or not team2:

        raise HTTPException(
            status_code=400,
            detail="Match team information is incomplete."
        )

    return [team1, team2]


# =====================================
# CREATE WINNER PREDICTION
# =====================================

@router.post("/")
def create_prediction(
    data: PredictionRequest,
    user=Depends(get_current_user)
):

    match_id = data.match_id.strip()
    predicted_winner = data.predicted_winner.strip()

    if not match_id or not predicted_winner:

        raise HTTPException(
            status_code=400,
            detail="Match ID and predicted team are required."
        )

    # =================================
    # FIND MATCH
    # =================================

    try:

        match = find_match(match_id)

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch match information."
        )

    if not match:

        raise HTTPException(
            status_code=404,
            detail="Match not found."
        )

    # =================================
    # CHECK MATCH STATUS
    # =================================

    if match.get("status") != "LIVE":

        raise HTTPException(
            status_code=400,
            detail="Predictions are closed for this match."
        )

    # =================================
    # VALIDATE TEAM
    # =================================

    teams = get_match_teams(match)

    if predicted_winner not in teams:

        raise HTTPException(
            status_code=400,
            detail="Please select a valid team."
        )

    # =================================
    # USER INFORMATION
    # =================================

    user_id = str(user["_id"])

    user_name = user.get("name", "User")

    # =================================
    # CHECK EXISTING PREDICTION
    # =================================

    try:

        existing = predictions_collection.find_one({
            "match_id": match_id,
            "user_id": user_id
        })

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to check existing prediction."
        )

    if existing:

        raise HTTPException(
            status_code=409,
            detail="You have already predicted for this match."
        )

    # =================================
    # SAVE PREDICTION
    # =================================

    prediction = {

        "match_id": match_id,

        "user_id": user_id,

        "user_name": user_name,

        "predicted_winner": predicted_winner,

        "points": 0,

        "result_status": "PENDING",

        "created_at": datetime.now(timezone.utc)
    }

    try:

        result = predictions_collection.insert_one(
            prediction
        )

    except DuplicateKeyError:

        raise HTTPException(
            status_code=409,
            detail="You have already predicted for this match."
        )

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to save prediction."
        )

    return {

        "success": True,

        "message": "Prediction submitted successfully!",

        "prediction_id": str(result.inserted_id),

        "match_id": match_id,

        "predicted_winner": predicted_winner,

        "points": 0,

        "result_status": "PENDING"
    }


# =====================================
# GET MY PREDICTIONS
# =====================================

@router.get("/me")
def my_predictions(
    user=Depends(get_current_user)
):

    try:

        predictions = list(
            predictions_collection.find(
                {
                    "user_id": str(user["_id"])
                },
                {
                    "_id": 0
                }
            ).sort(
                "created_at",
                -1
            )
        )

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch your predictions."
        )

    total_points = sum(
        int(item.get("points", 0))
        for item in predictions
    )

    correct_predictions = sum(
        1
        for item in predictions
        if item.get("result_status") == "CORRECT"
    )

    return {

        "success": True,

        "total_predictions": len(predictions),

        "correct_predictions": correct_predictions,

        "incorrect_predictions": sum(
            1
            for item in predictions
            if item.get("result_status") == "INCORRECT"
        ),

        "pending_predictions": sum(
            1
            for item in predictions
            if item.get("result_status", "PENDING") == "PENDING"
        ),

        "total_points": total_points,

        "predictions": predictions
    }


# =====================================
# ADMIN: SET MATCH RESULT
# =====================================

@router.post("/result")
def set_match_result(
    data: MatchResultRequest,
    admin=Depends(require_admin)
):

    match_id = data.match_id.strip()
    winner = data.winner.strip()

    if not match_id or not winner:

        raise HTTPException(
            status_code=400,
            detail="Match ID and winner are required."
        )

    # =================================
    # FIND MATCH
    # =================================

    try:

        match = find_match(match_id)

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to fetch match information."
        )

    if not match:

        raise HTTPException(
            status_code=404,
            detail="Match not found."
        )

    # =================================
    # MATCH MUST BE COMPLETED
    # =================================

    if match.get("status") != "COMPLETED":

        raise HTTPException(
            status_code=400,
            detail="Match must be completed first."
        )

    # =================================
    # VALIDATE WINNER
    # =================================

    teams = get_match_teams(match)

    if winner not in teams:

        raise HTTPException(
            status_code=400,
            detail="Invalid winning team."
        )

    now = datetime.now(timezone.utc)

    match_query = {
        "_id": match["_id"]
    }

    # =================================
    # SAVE MATCH RESULT
    # =================================

    try:

        matches_collection.update_one(
            match_query,
            {
                "$set": {
                    "winner": winner,
                    "result_updated_at": now
                }
            }
        )

        # =============================
        # CORRECT PREDICTIONS
        # =============================

        correct = predictions_collection.update_many(
            {
                "match_id": match_id,
                "predicted_winner": winner
            },
            {
                "$set": {
                    "points": POINTS_FOR_CORRECT_PREDICTION,
                    "result_status": "CORRECT",
                    "scored_at": now
                }
            }
        )

        # =============================
        # INCORRECT PREDICTIONS
        # =============================

        incorrect = predictions_collection.update_many(
            {
                "match_id": match_id,
                "predicted_winner": {
                    "$in": [
                        team
                        for team in teams
                        if team != winner
                    ]
                }
            },
            {
                "$set": {
                    "points": 0,
                    "result_status": "INCORRECT",
                    "scored_at": now
                }
            }
        )

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail=(
                "Unable to completely update match result. "
                "Please check the result before retrying."
            )
        )

    return {

        "success": True,

        "message": "Match result saved successfully!",

        "match_id": match_id,

        "winner": winner,

        "correct_predictions": correct.matched_count,

        "incorrect_predictions": incorrect.matched_count,

        "points_per_correct_prediction": POINTS_FOR_CORRECT_PREDICTION,

        "updated_by": admin.get("name", "Admin")
    }
