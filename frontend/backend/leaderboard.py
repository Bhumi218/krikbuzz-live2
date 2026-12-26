
from fastapi import APIRouter, HTTPException
from pymongo.errors import PyMongoError

from database import (
    predictions_collection,
    over_predictions_collection
)


# =====================================
# ROUTER
# =====================================

router = APIRouter(
    prefix="/api/leaderboard",
    tags=["Leaderboard"]
)


# =====================================
# GET LEADERBOARD
# =====================================

@router.get("/")
def get_leaderboard():

    users = {}

    # =====================================
    # HELPER: CREATE USER ENTRY
    # =====================================

    def create_user(user_id, user_name="Unknown"):

        user_id = str(user_id)

        if user_id not in users:

            users[user_id] = {

                "user_id": user_id,

                "user_name": user_name or "Unknown",

                "winner_points": 0,

                "over_points": 0,

                "total_points": 0,

                "winner_predictions": 0,

                "over_predictions": 0,

                "scored_predictions": 0,

                "pending_predictions": 0
            }

        elif (
            user_name
            and users[user_id]["user_name"] == "Unknown"
        ):

            users[user_id]["user_name"] = user_name

        return users[user_id]

    # =====================================
    # 1. WINNER PREDICTIONS
    # =====================================

    winner_pipeline = [

        {
            "$match": {
                "user_id": {
                    "$exists": True,
                    "$ne": None
                }
            }
        },

        {
            "$group": {

                "_id": "$user_id",

                "user_name": {
                    "$first": "$user_name"
                },

                "total_points": {
                    "$sum": {
                        "$ifNull": ["$points", 0]
                    }
                },

                "total_predictions": {
                    "$sum": 1
                }
            }
        }
    ]

    # =====================================
    # 2. OVER PREDICTIONS
    # =====================================

    over_pipeline = [

        {
            "$match": {
                "user_id": {
                    "$exists": True,
                    "$ne": None
                }
            }
        },

        {
            "$group": {

                "_id": "$user_id",

                "user_name": {
                    "$first": "$user_name"
                },

                "total_points": {
                    "$sum": {
                        "$cond": [

                            {"$eq": ["$scored", True]},

                            {"$ifNull": ["$points", 0]},

                            0
                        ]
                    }
                },

                "total_predictions": {
                    "$sum": 1
                },

                "scored_predictions": {
                    "$sum": {
                        "$cond": [
                            {"$eq": ["$scored", True]},
                            1,
                            0
                        ]
                    }
                },

                "pending_predictions": {
                    "$sum": {
                        "$cond": [
                            {"$eq": ["$scored", True]},
                            0,
                            1
                        ]
                    }
                }
            }
        }
    ]

    # =====================================
    # FETCH DATA
    # =====================================

    try:

        winner_predictions = list(
            predictions_collection.aggregate(
                winner_pipeline
            )
        )

        over_predictions = list(
            over_predictions_collection.aggregate(
                over_pipeline
            )
        )

    except PyMongoError:

        raise HTTPException(
            status_code=503,
            detail="Unable to load leaderboard."
        )

    # =====================================
    # 3. MERGE WINNER POINTS
    # =====================================

    for item in winner_predictions:

        user_id = item.get("_id")

        if user_id is None:
            continue

        user = create_user(
            user_id,
            item.get("user_name", "Unknown")
        )

        points = item.get("total_points", 0) or 0

        user["winner_points"] = points

        user["total_points"] += points

        user["winner_predictions"] = item.get(
            "total_predictions",
            0
        )

    # =====================================
    # 4. MERGE OVER POINTS
    # =====================================

    for item in over_predictions:

        user_id = item.get("_id")

        if user_id is None:
            continue

        user = create_user(
            user_id,
            item.get("user_name", "Unknown")
        )

        points = item.get("total_points", 0) or 0

        user["over_points"] = points

        user["total_points"] += points

        user["over_predictions"] = item.get(
            "total_predictions",
            0
        )

        user["scored_predictions"] = item.get(
            "scored_predictions",
            0
        )

        user["pending_predictions"] = item.get(
            "pending_predictions",
            0
        )

    # =====================================
    # 5. SORT LEADERBOARD
    # =====================================

    leaderboard = sorted(

        users.values(),

        key=lambda user: (

            -user["total_points"],

            str(user["user_name"]).lower(),

            user["user_id"]
        )
    )

    total_users = len(leaderboard)

    # =====================================
    # 6. TOP 10 USERS
    # =====================================

    leaderboard = leaderboard[:10]

    for index, user in enumerate(
        leaderboard,
        start=1
    ):

        user["rank"] = index

    # =====================================
    # 7. RESPONSE
    # =====================================

    return {

        "success": True,

        "leaderboard": leaderboard,

        "total_users": total_users
    }
