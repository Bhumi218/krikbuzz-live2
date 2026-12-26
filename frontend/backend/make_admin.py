
from dotenv import load_dotenv
from database import users_collection


load_dotenv()


def make_admin():

    print("\n===== KRIKBUZZ ADMIN SETUP =====")

    email = input("Enter your registered email: ").strip().lower()

    if not email:
        print("Email is required!")
        return

    user = users_collection.find_one({
        "email": email
    })

    if not user:
        print("User not found. Please signup first.")
        return

    if user.get("role") == "admin":
        print("This account is already an Admin!")
        return

    confirmation = input(
        f"Promote {user['name']} to Admin? (yes/no): "
    ).strip().lower()

    if confirmation != "yes":
        print("Admin setup cancelled.")
        return

    users_collection.update_one(
        {"_id": user["_id"]},
        {"$set": {"role": "admin"}}
    )

    print("\nAdmin role assigned successfully!")
    print("Name:", user["name"])
    print("Email:", user["email"])
    print("Role: admin")


if __name__ == "__main__":
    make_admin()
