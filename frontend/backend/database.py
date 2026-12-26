
import os

from pymongo import MongoClient, ASCENDING
from pymongo.errors import PyMongoError


# =====================================
# MONGODB CONNECTION
# =====================================

MONGO_URL = os.getenv(
    "MONGO_URL",
    "mongodb://localhost:27017/"
)

client = MongoClient(
    MONGO_URL,
    serverSelectionTimeoutMS=5000
)

db = client["krikbuzz_live"]


# =====================================
# COLLECTIONS
# =====================================

users_collection = db["users"]

matches_collection = db["matches"]

balls_collection = db["balls"]

predictions_collection = db["predictions"]

chat_collection = db["chat"]

over_predictions_collection = db["over_predictions"]


# =====================================
# DATABASE INDEXES
# =====================================

DATABASE_INDEXES = [

    # Users
    (
        users_collection,
        [("email", ASCENDING)],
        {
            "unique": True,
            "name": "users_email_unique"
        }
    ),

    # Matches
    (
        matches_collection,
        [("id", ASCENDING)],
        {
            "name": "matches_id_lookup"
        }
    ),

    (
        matches_collection,
        [("match_id", ASCENDING)],
        {
            "name": "matches_match_id_lookup"
        }
    ),

    # Balls: WebSocket sequence and history
    (
        balls_collection,
        [
            ("match_id", ASCENDING),
            ("seq", ASCENDING)
        ],
        {
            "name": "balls_match_sequence"
        }
    ),

    # Balls: Over scoring
    (
        balls_collection,
        [
            ("match_id", ASCENDING),
            ("innings", ASCENDING),
            ("over", ASCENDING),
            ("legal_ball", ASCENDING)
        ],
        {
            "name": "balls_over_scoring"
        }
    ),

    # Winner predictions
    # One user can predict only once per match
    (
        predictions_collection,
        [
            ("match_id", ASCENDING),
            ("user_id", ASCENDING)
        ],
        {
            "unique": True,
            "name": "predictions_user_unique"
        }
    ),

    # Over predictions
    # One user can predict only once per over
    (
        over_predictions_collection,
        [
            ("match_id", ASCENDING),
            ("innings", ASCENDING),
            ("over", ASCENDING),
            ("user_id", ASCENDING)
        ],
        {
            "unique": True,
            "name": "over_predictions_unique_user"
        }
    ),

    # Chat history
    (
        chat_collection,
        [
            ("match_id", ASCENDING),
            ("created_at", ASCENDING)
        ],
        {
            "name": "chat_match_history"
        }
    )
]


# =====================================
# CREATE DATABASE INDEXES
# =====================================

def create_database_indexes():

    successful = 0

    failed = 0

    for collection, fields, options in DATABASE_INDEXES:

        try:

            collection.create_index(
                fields,
                **options
            )

            successful += 1

            print(
                f"Index created: {options['name']}"
            )

        except PyMongoError as error:

            failed += 1

            print(
                f"Index creation failed: "
                f"{options['name']} - {error}"
            )

    print(
        f"Index Summary: {successful} successful, "
        f"{failed} failed."
    )

    return failed == 0


# =====================================
# CONNECTION CHECK
# =====================================

try:

    client.admin.command("ping")

    print("MongoDB Connected Successfully!")

    indexes_created = create_database_indexes()

    if indexes_created:

        print("All Database Indexes Created Successfully!")

    else:

        print("Some Database Indexes Could Not Be Created.")

except PyMongoError as error:

    print(
        "MongoDB Connection Failed:",
        repr(error)
    )
