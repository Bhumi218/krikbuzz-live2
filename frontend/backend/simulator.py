
import asyncio
import random
from copy import deepcopy
from datetime import datetime, timezone

from database import (
    matches_collection,
    balls_collection,
    over_predictions_collection
)

from websocket_manager import manager
from ai_service import generate_ball_commentary
from prediction_lock import prediction_lock


# =====================================
# CONFIGURATION
# =====================================

BALL_INTERVAL = 3

MAX_OVERS = 20
MAX_WICKETS = 10

COMMENTARY_TIMEOUT = 8

RUNS_OPTIONS = [0, 1, 2, 3, 4, 6]

EXTRA_TYPES = [
    "wide",
    "no_ball",
    "bye",
    "leg_bye"
]

BUCKETS = [
    "0-5",
    "6-10",
    "11+"
]

DEMO_MATCH_ID = "demo"


# =====================================
# PLAYER DATA
# =====================================

def create_players(team):
    return [
        f"{team} Player {i}"
        for i in range(1, 12)
    ]


# =====================================
# MATCH HELPERS
# =====================================

def get_bucket(runs):
    if runs <= 5:
        return "0-5"

    if runs <= 10:
        return "6-10"

    return "11+"


def get_prediction_points(predicted, actual):
    if predicted == actual:
        return 10

    try:
        difference = abs(
            BUCKETS.index(predicted)
            - BUCKETS.index(actual)
        )

        if difference == 1:
            return 3

    except ValueError:
        pass

    return 0


def get_next_sequence(match_id):
    last_ball = balls_collection.find_one(
        {"match_id": match_id},
        sort=[("seq", -1)]
    )

    if not last_ball:
        return 1

    try:
        return int(last_ball.get("seq", 0)) + 1

    except (TypeError, ValueError):
        return 1


def format_overs(legal_balls):
    return f"{legal_balls // 6}.{legal_balls % 6}"


def get_run_rate(runs, legal_balls):
    if legal_balls == 0:
        return 0

    return round(
        runs / (legal_balls / 6),
        2
    )


def get_match(match_id):
    return matches_collection.find_one({
        "$or": [
            {"id": match_id},
            {"match_id": match_id}
        ]
    })


# =====================================
# RESET COMPLETED DEMO MATCH
# =====================================

def reset_completed_demo_match():

    match = get_match(DEMO_MATCH_ID)

    if not match:
        print("Cannot reset: demo match not found.")
        return False

    if match.get("status") != "COMPLETED":
        return False

    print("Resetting completed demo match...")

    with prediction_lock:

        # Delete only demo match balls
        balls_result = balls_collection.delete_many({
            "match_id": DEMO_MATCH_ID
        })

        # Delete only demo match over predictions
        predictions_result = over_predictions_collection.delete_many({
            "match_id": DEMO_MATCH_ID
        })

        # Reset only the demo match
        matches_collection.update_one(
            {
                "$or": [
                    {"id": DEMO_MATCH_ID},
                    {"match_id": DEMO_MATCH_ID}
                ]
            },
            {
                "$set": {
                    "id": DEMO_MATCH_ID,
                    "match_id": DEMO_MATCH_ID,

                    "score": "0/0",
                    "runs": 0,
                    "wickets": 0,
                    "overs": "0.0",
                    "run_rate": 0,

                    "status": "LIVE",

                    "innings": 1,
                    "current_innings": 1,

                    "batting_team": match.get(
                        "team1", "India"
                    ),

                    "bowling_team": match.get(
                        "team2", "Australia"
                    ),

                    "target": None,

                    "first_innings_score": None,
                    "second_innings_score": None,

                    "batsman_stats": {},
                    "bowler_stats": {},

                    "simulation_state": None,

                    "winner": None,
                    "result": None,
                    "completed_at": None,

                    "updated_at": datetime.now(timezone.utc)
                }
            }
        )

    print(
        "Demo match reset successfully.",
        "Balls deleted:", balls_result.deleted_count,
        "Over predictions deleted:", predictions_result.deleted_count
    )

    return True


# =====================================
# OVER PREDICTION SCORING
# =====================================

def score_completed_over(
    match_id,
    innings,
    over_number
):
    completed_balls = list(
        balls_collection.find({
            "match_id": match_id,
            "innings": innings,
            "over": over_number,
            "legal_ball": True
        })
    )

    if len(completed_balls) < 6:
        return None

    over_balls = list(
        balls_collection.find({
            "match_id": match_id,
            "innings": innings,
            "over": over_number
        })
    )

    actual_runs = sum(
        int(ball.get("runs", 0))
        for ball in over_balls
    )

    actual_bucket = get_bucket(actual_runs)

    predictions = list(
        over_predictions_collection.find({
            "match_id": match_id,
            "innings": innings,
            "over": over_number,
            "scored": {"$ne": True}
        })
    )

    scored_count = 0

    for prediction in predictions:
        predicted_bucket = prediction.get(
            "bucket",
            prediction.get("predicted_bucket", "")
        )

        points = get_prediction_points(
            predicted_bucket,
            actual_bucket
        )

        result = over_predictions_collection.update_one(
            {
                "_id": prediction["_id"],
                "scored": {"$ne": True}
            },
            {
                "$set": {
                    "actual_runs": actual_runs,
                    "actual_bucket": actual_bucket,
                    "points": points,
                    "scored": True,
                    "scored_at": datetime.now(timezone.utc)
                }
            }
        )

        if result.modified_count:
            scored_count += 1

    return {
        "match_id": match_id,
        "innings": innings,
        "over": over_number,
        "actual_runs": actual_runs,
        "actual_bucket": actual_bucket,
        "scored_predictions": scored_count
    }


# =====================================
# RECOVER COMPLETED OVER PREDICTIONS
# =====================================

def reconcile_completed_overs(
    match_id,
    innings_number
):
    """
    Server restart ke baad completed overs ki
    pending prediction scoring recover karta hai.
    """

    balls = list(
        balls_collection.find({
            "match_id": match_id,
            "innings": innings_number
        })
    )

    over_numbers = {
        ball.get("over")
        for ball in balls
        if ball.get("over") is not None
    }

    results = []

    for over_number in sorted(over_numbers):
        result = score_completed_over(
            match_id,
            innings_number,
            over_number
        )

        if result:
            results.append(result)

    return results


# =====================================
# FALLBACK COMMENTARY
# =====================================

def fallback_commentary(
    batsman,
    runs,
    wicket,
    extra_type
):
    if wicket:
        return f"{batsman} is out! A wicket for the bowling team."

    if extra_type == "wide":
        return "Wide ball! An extra run for the batting team."

    if extra_type == "no_ball":
        return "No ball! An extra run and a free hit opportunity."

    if extra_type == "bye":
        return "Bye runs added to the team total."

    if extra_type == "leg_bye":
        return "Leg bye runs added to the team total."

    if runs == 6:
        return "That's a huge six!"

    if runs == 4:
        return "Beautiful boundary! Four runs."

    if runs == 0:
        return "Dot ball. Good delivery by the bowler."

    return f"{runs} run{'s' if runs != 1 else ''} taken."


# =====================================
# AI COMMENTARY
# =====================================

async def generate_commentary(
    batsman,
    runs,
    wicket,
    extra_type
):
    fallback = fallback_commentary(
        batsman,
        runs,
        wicket,
        extra_type
    )

    try:
        commentary = await asyncio.wait_for(
            asyncio.to_thread(
                generate_ball_commentary,
                batsman,
                runs,
                wicket,
                extra_type
            ),
            timeout=COMMENTARY_TIMEOUT
        )

        if not commentary:
            return fallback

        commentary = str(commentary).strip()

        if not commentary:
            return fallback

        return commentary[:250]

    except asyncio.TimeoutError:
        print("AI Commentary Timeout. Using fallback.")
        return fallback

    except Exception as error:
        print("AI Commentary Error:", repr(error))
        return fallback


# =====================================
# INITIALIZE INNINGS
# =====================================

def create_innings(
    team1,
    team2,
    innings_number=1
):
    return {
        "innings": innings_number,
        "batting_team": team1,
        "bowling_team": team2,
        "runs": 0,
        "wickets": 0,
        "legal_balls": 0,
        "target": None,
        "striker": 0,
        "non_striker": 1,
        "next_batsman": 2,
        "players": create_players(team1),
        "bowler": f"{team2} Player 1",
        "batsman_stats": {},
        "bowler_stats": {}
    }


# =====================================
# PLAYER STATISTICS
# =====================================

def update_batsman_stats(
    innings,
    batsman,
    batter_runs,
    faced_ball
):
    stats = innings["batsman_stats"]

    if batsman not in stats:
        stats[batsman] = {
            "runs": 0,
            "balls": 0,
            "fours": 0,
            "sixes": 0,
            "out": False
        }

    stats[batsman]["runs"] += batter_runs

    if faced_ball:
        stats[batsman]["balls"] += 1

    if batter_runs == 4:
        stats[batsman]["fours"] += 1

    if batter_runs == 6:
        stats[batsman]["sixes"] += 1


def update_bowler_stats(
    innings,
    bowler,
    conceded_runs,
    legal_ball,
    wicket
):
    stats = innings["bowler_stats"]

    if bowler not in stats:
        stats[bowler] = {
            "runs": 0,
            "balls": 0,
            "wickets": 0
        }

    stats[bowler]["runs"] += conceded_runs

    if legal_ball:
        stats[bowler]["balls"] += 1

    if wicket:
        stats[bowler]["wickets"] += 1


# =====================================
# SAVE MATCH STATE
# =====================================

def save_match_state(
    match_id,
    innings,
    status
):
    score = f"{innings['runs']}/{innings['wickets']}"

    overs = format_overs(
        innings["legal_balls"]
    )

    run_rate = get_run_rate(
        innings["runs"],
        innings["legal_balls"]
    )

    matches_collection.update_one(
        {
            "$or": [
                {"id": match_id},
                {"match_id": match_id}
            ]
        },
        {
            "$set": {
                "id": match_id,
                "match_id": match_id,
                "score": score,
                "runs": innings["runs"],
                "wickets": innings["wickets"],
                "overs": overs,
                "run_rate": run_rate,
                "status": status,
                "innings": innings["innings"],
                "current_innings": innings["innings"],
                "batting_team": innings["batting_team"],
                "bowling_team": innings["bowling_team"],
                "target": innings["target"],
                "batsman_stats": innings["batsman_stats"],
                "bowler_stats": innings["bowler_stats"],
                "simulation_state": deepcopy(innings),
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )


# =====================================
# WEBSOCKET BROADCAST
# =====================================

async def broadcast_event(match_id, event):
    await manager.broadcast(
        match_id,
        event
    )


# =====================================
# SIMULATE ONE DELIVERY
# =====================================

async def simulate_delivery(match_id, innings):

    if innings["wickets"] >= MAX_WICKETS:
        return

    if innings["legal_balls"] >= MAX_OVERS * 6:
        return

    striker_index = innings["striker"]

    if striker_index >= len(innings["players"]):
        return

    batsman = innings["players"][striker_index]
    bowler = innings["bowler"]

    over_number = (
        innings["legal_balls"] // 6
    ) + 1

    is_extra = random.random() < 0.06

    extra_type = None
    legal_ball = True
    wicket = False
    batter_runs = 0
    extra_runs = 0
    faced_ball = True
    running_runs = 0

    # =================================
    # DELIVERY RESULT
    # =================================

    if is_extra:

        extra_type = random.choice(EXTRA_TYPES)

        if extra_type == "wide":

            legal_ball = False
            faced_ball = False

            running_runs = random.choice([0, 0, 1, 2])
            extra_runs = 1 + running_runs

        elif extra_type == "no_ball":

            legal_ball = False
            faced_ball = True

            extra_runs = 1
            batter_runs = random.choice([0, 0, 1, 2])

        elif extra_type == "bye":

            batter_runs = 0
            extra_runs = random.choice([1, 2, 3])

        elif extra_type == "leg_bye":

            batter_runs = 0
            extra_runs = random.choice([1, 2, 3])

    else:

        batter_runs = random.choice(RUNS_OPTIONS)

        wicket = random.random() < 0.035

        if wicket:
            batter_runs = 0

    total_runs = batter_runs + extra_runs

    # =================================
    # BOWLER CONCEDED RUNS
    # =================================

    if extra_type in ["bye", "leg_bye"]:
        conceded_runs = 0
    else:
        conceded_runs = total_runs

    # =================================
    # UPDATE STATISTICS
    # =================================

    update_batsman_stats(
        innings,
        batsman,
        batter_runs,
        faced_ball
    )

    update_bowler_stats(
        innings,
        bowler,
        conceded_runs,
        legal_ball,
        wicket
    )

    # =================================
    # UPDATE SCORE
    # =================================

    innings["runs"] += total_runs

    if legal_ball:
        innings["legal_balls"] += 1

    # =================================
    # HANDLE WICKET
    # =================================

    if wicket:

        innings["wickets"] += 1

        innings["batsman_stats"][batsman]["out"] = True

        if innings["next_batsman"] < len(innings["players"]):

            innings["striker"] = innings["next_batsman"]
            innings["next_batsman"] += 1

    else:

        if extra_type == "wide":
            strike_runs = running_runs

        elif extra_type == "no_ball":
            strike_runs = batter_runs

        else:
            strike_runs = total_runs

        if strike_runs % 2 == 1:

            innings["striker"], innings["non_striker"] = (
                innings["non_striker"],
                innings["striker"]
            )

    # =================================
    # OVER COMPLETION
    # =================================

    over_completed = (
        legal_ball
        and innings["legal_balls"] % 6 == 0
    )

    if over_completed:

        innings["striker"], innings["non_striker"] = (
            innings["non_striker"],
            innings["striker"]
        )

        innings["bowler"] = (
            f"{innings['bowling_team']} Player "
            f"{(innings['legal_balls'] // 6) % 5 + 1}"
        )

    # =================================
    # GENERATE SEQUENCE
    # =================================

    seq = get_next_sequence(match_id)
    ball_number = innings["legal_balls"]

    # =================================
    # AI COMMENTARY
    # =================================

    commentary = await generate_commentary(
        batsman,
        total_runs,
        wicket,
        extra_type
    )

    created_at = datetime.now(timezone.utc)

    # =================================
    # BALL DATA
    # =================================

    ball_data = {
        "match_id": match_id,
        "seq": seq,
        "ball_number": ball_number,
        "innings": innings["innings"],
        "over": over_number,
        "batsman": batsman,
        "bowler": bowler,
        "runs": total_runs,
        "batter_runs": batter_runs,
        "extra_runs": extra_runs,
        "wicket": wicket,
        "extra_type": extra_type,
        "legal_ball": legal_ball,
        "commentary": commentary,
        "score": f"{innings['runs']}/{innings['wickets']}",
        "overs": format_overs(innings["legal_balls"]),
        "run_rate": get_run_rate(
            innings["runs"],
            innings["legal_balls"]
        ),
        "created_at": created_at
    }

    # =================================
    # PREDICTION / BALL SAVE LOCK
    # =================================

    with prediction_lock:

        balls_collection.insert_one(
            ball_data.copy()
        )

        save_match_state(
            match_id,
            innings,
            "LIVE"
        )

    # =================================
    # WEBSOCKET EVENT
    # =================================

    ball_event = {
        **ball_data,
        "created_at": created_at.isoformat()
    }

    await broadcast_event(
        match_id,
        {
            "type": "ball",
            "match_id": match_id,
            "seq": seq,
            "score": ball_data["score"],
            "overs": ball_data["overs"],
            "run_rate": ball_data["run_rate"],
            "ball": ball_event
        }
    )

    # =================================
    # SCORE COMPLETED OVER
    # =================================

    if over_completed:

        scoring_result = score_completed_over(
            match_id,
            innings["innings"],
            over_number
        )

        await broadcast_event(
            match_id,
            {
                "type": "over_completed",
                "match_id": match_id,
                "innings": innings["innings"],
                "over": over_number,
                "score": ball_data["score"],
                "prediction_scoring": scoring_result
            }
        )


# =====================================
# MATCH RESULT
# =====================================

def get_match_result(
    first_score,
    second_score,
    team1,
    team2
):
    if second_score > first_score:

        return {
            "winner": team2,
            "result": f"{team2} won the match"
        }

    if second_score < first_score:

        return {
            "winner": team1,
            "result": f"{team1} won the match"
        }

    return {
        "winner": None,
        "result": "Match tied"
    }


# =====================================
# MAIN SIMULATOR WITH RESTART RECOVERY
# =====================================

async def simulate_balls():

    while True:

        try:

            match = get_match(DEMO_MATCH_ID)

            if not match:

                print("Demo match not found.")
                await asyncio.sleep(5)
                continue

            # =================================
            # AUTO RESET COMPLETED DEMO MATCH
            # =================================

            if match.get("status") == "COMPLETED":

                reset_completed_demo_match()

                # Fresh match state load karo
                match = get_match(DEMO_MATCH_ID)

                if not match:
                    await asyncio.sleep(5)
                    continue

                # Reset ke baad fresh innings start hogi
                print("Starting fresh demo match.")

            team1 = match.get("team1", "India")
            team2 = match.get("team2", "Australia")

            saved_state = match.get("simulation_state")
            match_status = match.get("status")

            first_innings_score = None

            # =================================
            # RESTORE SAVED INNINGS
            # =================================

            if (
                match_status == "LIVE"
                and isinstance(saved_state, dict)
                and saved_state.get("innings") in [1, 2]
            ):

                innings = saved_state

                if innings["innings"] == 2:

                    first_innings_score = int(
                        match.get("first_innings_score", 0)
                    )

                print(
                    "Resuming saved innings:",
                    innings["innings"],
                    innings["runs"],
                    innings["wickets"],
                    format_overs(innings["legal_balls"])
                )

            # =================================
            # START SECOND INNINGS AFTER BREAK
            # =================================

            elif match_status == "INNINGS_BREAK":

                first_innings_score = int(
                    match.get("first_innings_score", 0)
                )

                innings = create_innings(
                    team2,
                    team1,
                    2
                )

                innings["target"] = first_innings_score + 1

                save_match_state(
                    DEMO_MATCH_ID,
                    innings,
                    "LIVE"
                )

            # =================================
            # START NEW FIRST INNINGS
            # =================================

            else:

                innings = create_innings(
                    team1,
                    team2,
                    1
                )

                save_match_state(
                    DEMO_MATCH_ID,
                    innings,
                    "LIVE"
                )

                print("Starting a new demo match.")

            # =================================
            # RECOVER COMPLETED OVER SCORING
            # =================================

            reconcile_completed_overs(
                DEMO_MATCH_ID,
                innings["innings"]
            )

            # =================================
            # FIRST INNINGS
            # =================================

            if innings["innings"] == 1:

                while (
                    innings["legal_balls"] < MAX_OVERS * 6
                    and innings["wickets"] < MAX_WICKETS
                ):

                    await simulate_delivery(
                        DEMO_MATCH_ID,
                        innings
                    )

                    await asyncio.sleep(BALL_INTERVAL)

                first_innings_score = innings["runs"]

                matches_collection.update_one(
                    {
                        "$or": [
                            {"id": DEMO_MATCH_ID},
                            {"match_id": DEMO_MATCH_ID}
                        ]
                    },
                    {
                        "$set": {
                            "first_innings_score": first_innings_score
                        }
                    }
                )

                save_match_state(
                    DEMO_MATCH_ID,
                    innings,
                    "INNINGS_BREAK"
                )

                await broadcast_event(
                    DEMO_MATCH_ID,
                    {
                        "type": "innings_break",
                        "innings": 1,
                        "score": f"{innings['runs']}/{innings['wickets']}",
                        "target": first_innings_score + 1
                    }
                )

                await asyncio.sleep(5)

                # Initialize second innings

                innings = create_innings(
                    team2,
                    team1,
                    2
                )

                innings["target"] = first_innings_score + 1

                save_match_state(
                    DEMO_MATCH_ID,
                    innings,
                    "LIVE"
                )

            # =================================
            # SECOND INNINGS
            # =================================

            if innings["innings"] == 2:

                if first_innings_score is None:

                    latest_match = get_match(DEMO_MATCH_ID)

                    first_innings_score = int(
                        latest_match.get("first_innings_score", 0)
                    )

                if innings["target"] is None:

                    innings["target"] = first_innings_score + 1

                    save_match_state(
                        DEMO_MATCH_ID,
                        innings,
                        "LIVE"
                    )

                while (
                    innings["legal_balls"] < MAX_OVERS * 6
                    and innings["wickets"] < MAX_WICKETS
                    and innings["runs"] < innings["target"]
                ):

                    await simulate_delivery(
                        DEMO_MATCH_ID,
                        innings
                    )

                    await asyncio.sleep(BALL_INTERVAL)

            # =================================
            # FINAL RESULT
            # =================================

            result = get_match_result(
                first_innings_score,
                innings["runs"],
                team1,
                team2
            )

            completed_at = datetime.now(timezone.utc)

            final_result = {
                "status": "COMPLETED",
                "winner": result["winner"],
                "result": result["result"],
                "first_innings_score": first_innings_score,
                "second_innings_score": innings["runs"],
                "completed_at": completed_at
            }

            matches_collection.update_one(
                {
                    "$or": [
                        {"id": DEMO_MATCH_ID},
                        {"match_id": DEMO_MATCH_ID}
                    ]
                },
                {
                    "$set": final_result
                }
            )

            websocket_result = {
                **final_result,
                "completed_at": completed_at.isoformat()
            }

            await broadcast_event(
                DEMO_MATCH_ID,
                {
                    "type": "match_completed",
                    **websocket_result
                }
            )

            print(
                "Demo match completed:",
                result["result"]
            )

            # Next outer loop automatically resets the demo match

        except asyncio.CancelledError:
            raise

        except Exception as error:

            print(
                "Simulator Error:",
                repr(error)
            )

            await asyncio.sleep(5)
