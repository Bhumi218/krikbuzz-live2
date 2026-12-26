
from database import matches_collection, balls_collection

matches_collection.update_one(
    {"id": "demo"},
    {
        "$set": {
            "score": "145/3",
            "overs": "15.2",
            "run_rate": 9.45,
            "status": "LIVE"
        }
    },
    upsert=True
)

balls_collection.delete_many({"match_id": "demo"})

print("Match Reset Successfully!")
print(matches_collection.find_one({"id": "demo"}, {"_id": 0}))
