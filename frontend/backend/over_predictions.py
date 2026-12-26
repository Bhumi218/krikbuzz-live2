
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError, PyMongoError

from database import (
    matches_collection,
    balls_collection,
    over_predictions_collection
)

from auth import get_current_user
from prediction_lock import prediction_lock


router = APIRouter(
    prefix="/api/matches",
    tags=["Over Predictions"]
)

BUCKETS = ["0-5", "6-10", "11+"]
MAX_OVERS = 20


class OverPredictionRequest(BaseModel):
    innings: int = Field(default=1, ge=1, le=2)
    over: int = Field(ge=1, le=MAX_OVERS)
    bucket: str = Field(min_length=1, max_length=10)


def find_match(match_id):
    return matches_collection.find_one({
        "$or": [
            {"id": match_id},
            {"match_id": match_id}
        ]
    })


def get_match_identifiers(match_id, match):
    identifiers = {
        str(match_id),
        str(match.get("id", "")),
        str(match.get("match_id", ""))
    }

    return [item for item in identifiers if item.strip()]


def get_total_balls(overs):
    try:
        parts = str(overs).strip().split(".")

        if len(parts) > 2:
            raise ValueError()

        completed = int(parts[0])
        remaining = int(parts[1]) if len(parts) == 2 else 0

        if (
            completed < 0
            or remaining < 0
            or remaining > 5
            or completed > MAX_OVERS
            or (completed == MAX_OVERS and remaining > 0)
        ):
            raise ValueError()

        return completed * 6 + remaining

    except (ValueError, TypeError, IndexError):
        raise HTTPException(
            status_code=400,
            detail="Invalid match over data."
        )


def get_next_predictable_over(total_balls):
    completed_overs = total_balls // 6
    balls_in_current_over = total_balls % 6

    if balls_in_current_over == 0:
        return completed_overs + 1

    return completed_overs + 2


def get_current_innings(match):
    try:
        innings = int(
            match.get("current_innings", match.get("innings", 1))
        )
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=400,
            detail="Invalid match innings data."
        )

    if innings not in [1, 2]:
        raise HTTPException(
            status_code=400,
            detail="Invalid match innings data."
        )

    return innings


def has_over_started(match_id, match, innings, over):
    identifiers = get_match_identifiers(match_id, match)

    try:
        return balls_collection.find_one(
            {
                "$or": [
                    {"match_id": {"$in": identifiers}},
                    {"id": {"$in": identifiers}}
                ],
                "innings": innings,
                "over": over
            },
            {"_id": 1}
        ) is not None

    except PyMongoError:
        raise HTTPException(
            status_code=503,
            detail="Unable to verify over status."
        )


def get_prediction_window(match_id, match):
    if match.get("status") != "LIVE":
        return {
            "open": False,
            "over": None,
            "innings": None
        }

    current_innings = get_current_innings(match)

    if match.get("overs") is None:
        raise HTTPException(
            status_code=400,
            detail="Match over information is unavailable."
        )

    total_balls = get_total_balls(match["overs"])
    expected_over = get_next_predictable_over(total_balls)

    while (
        expected_over <= MAX_OVERS
        and has_over_started(
            match_id,
            match,
            current_innings,
            expected_over
        )
    ):
        expected_over += 1

    if expected_over > MAX_OVERS:
        return {
            "open": False,
            "over": None,
            "innings": current_innings
        }

    return {
        "open": True,
        "over": expected_over,
        "innings": current_innings
    }


# =====================================
# CREATE OVER PREDICTION
# =====================================

@router.post("/{match_id}/predictions")
def create_over_prediction(
    match_id: str,
    data: OverPredictionRequest,
    user=Depends(get_current_user)
):
    match_id = match_id.strip()
    bucket = data.bucket.strip()

    if not match_id:
        raise HTTPException(
            400,
            "Match ID cannot be empty."
        )

    if bucket not in BUCKETS:
        raise HTTPException(
            400,
            "Choose 0-5, 6-10 or 11+."
        )

    user_id = str(user["_id"])
    user_name = user.get("name", "User")

    # Shared lock: prediction validation and saving.
    with prediction_lock:

        match = find_match(match_id)

        if not match:
            raise HTTPException(404, "Match not found.")

        window = get_prediction_window(match_id, match)

        if not window["open"]:
            raise HTTPException(
                400,
                "No over predictions are currently open."
            )

        if data.innings != window["innings"]:
            raise HTTPException(
                400,
                f"Predictions are open for innings {window['innings']} only."
            )

        if data.over != window["over"]:
            raise HTTPException(
                400,
                f"Predictions are open for over {window['over']} only."
            )

        # Check duplicate prediction.
        try:
            existing = over_predictions_collection.find_one({
                "match_id": match_id,
                "innings": data.innings,
                "over": data.over,
                "user_id": user_id
            })

        except PyMongoError:
            raise HTTPException(
                503,
                "Unable to check existing prediction."
            )

        if existing:
            raise HTTPException(
                409,
                "You have already predicted for this over."
            )

        # Final match and over check while holding the lock.
        latest_match = find_match(match_id)

        if not latest_match:
            raise HTTPException(404, "Match not found.")

        latest_window = get_prediction_window(
            match_id,
            latest_match
        )

        if (
            not latest_window["open"]
            or latest_window["innings"] != data.innings
            or latest_window["over"] != data.over
        ):
            raise HTTPException(
                409,
                "This over has started or its prediction window has closed."
            )

        prediction = {
            "match_id": match_id,
            "innings": data.innings,
            "over": data.over,
            "user_id": user_id,
            "user_name": user_name,
            "bucket": bucket,
            "points": 0,
            "actual_runs": None,
            "actual_bucket": None,
            "scored": False,
            "created_at": datetime.now(timezone.utc)
        }

        try:
            result = over_predictions_collection.insert_one(
                prediction
            )

        except DuplicateKeyError:
            raise HTTPException(
                409,
                "You have already predicted for this over."
            )

        except PyMongoError:
            raise HTTPException(
                503,
                "Unable to save prediction."
            )

    return {
        "success": True,
        "message": "Over prediction submitted successfully!",
        "prediction_id": str(result.inserted_id),
        "match_id": match_id,
        "innings": data.innings,
        "over": data.over,
        "bucket": bucket,
        "points": 0,
        "scored": False,
        "status": "LOCKED"
    }


# =====================================
# PUBLIC PREDICTION WINDOW
# =====================================

@router.get("/{match_id}/prediction-window")
def get_over_prediction_window(match_id: str):
    match_id = match_id.strip()

    if not match_id:
        raise HTTPException(
            400,
            "Match ID cannot be empty."
        )

    match = find_match(match_id)

    if not match:
        raise HTTPException(404, "Match not found.")

    window = get_prediction_window(match_id, match)

    return {
        "success": True,
        "match_id": match_id,
        "prediction_open": window["open"],
        "innings": window["innings"],
        "over": window["over"],
        "buckets": BUCKETS
    }


# =====================================
# GET MY OVER PREDICTIONS
# =====================================

@router.get("/{match_id}/predictions/me")
def get_my_over_predictions(
    match_id: str,
    user=Depends(get_current_user)
):
    match_id = match_id.strip()

    if not match_id:
        raise HTTPException(
            400,
            "Match ID cannot be empty."
        )

    match = find_match(match_id)

    if not match:
        raise HTTPException(404, "Match not found.")

    try:
        predictions = list(
            over_predictions_collection.find(
                {
                    "match_id": match_id,
                    "user_id": str(user["_id"])
                },
                {"_id": 0}
            ).sort([
                ("innings", 1),
                ("over", 1)
            ])
        )

    except PyMongoError:
        raise HTTPException(
            503,
            "Unable to fetch predictions."
        )

    total_points = sum(
        int(item.get("points", 0))
        for item in predictions
    )

    scored_predictions = sum(
        1 for item in predictions
        if item.get("scored") is True
    )

    return {
        "success": True,
        "match_id": match_id,
        "total_predictions": len(predictions),
        "scored_predictions": scored_predictions,
        "pending_predictions": len(predictions) - scored_predictions,
        "total_points": total_points,
        "predictions": predictions
    }
