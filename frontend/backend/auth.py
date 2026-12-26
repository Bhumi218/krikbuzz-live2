
from datetime import datetime, timedelta, timezone
import os

import jwt
from dotenv import load_dotenv
from pwdlib import PasswordHash

from fastapi import APIRouter, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from pydantic import BaseModel, EmailStr, Field

from pymongo.errors import DuplicateKeyError, PyMongoError
from bson import ObjectId

from database import users_collection


# =====================================
# CONFIGURATION
# =====================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

load_dotenv(os.path.join(BASE_DIR, ".env"))

router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"]
)

password_hash = PasswordHash.recommended()

security = HTTPBearer()

SECRET_KEY = os.getenv("JWT_SECRET_KEY")

if not SECRET_KEY:
    raise RuntimeError(
        "JWT_SECRET_KEY environment variable is missing"
    )

ALGORITHM = "HS256"

ACCESS_TOKEN_EXPIRE_MINUTES = 60


# =====================================
# REQUEST MODELS
# =====================================

class SignupRequest(BaseModel):

    name: str = Field(min_length=1, max_length=100)

    email: EmailStr

    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):

    email: EmailStr

    password: str = Field(min_length=1, max_length=128)


# =====================================
# JWT TOKEN
# =====================================

def create_access_token(
    user_id: str,
    role: str = "user"
):

    expire = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": user_id,
        "role": role,
        "exp": expire
    }

    return jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM
    )


# =====================================
# CURRENT USER VERIFICATION
# =====================================

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):

    token = credentials.credentials

    try:

        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )

        user_id = payload.get("sub")

        if not user_id or not ObjectId.is_valid(user_id):

            raise HTTPException(
                status_code=401,
                detail="Invalid authentication token"
            )

    except jwt.ExpiredSignatureError:

        raise HTTPException(
            status_code=401,
            detail="Token has expired. Please login again."
        )

    except jwt.InvalidTokenError:

        raise HTTPException(
            status_code=401,
            detail="Invalid authentication token"
        )

    user = users_collection.find_one({
        "_id": ObjectId(user_id)
    })

    if not user:

        raise HTTPException(
            status_code=401,
            detail="User not found"
        )

    return {
        "_id": user["_id"],
        "name": user.get("name", "Unknown"),
        "email": user.get("email", ""),
        "role": user.get("role", "user")
    }


# =====================================
# ADMIN PERMISSION
# =====================================

def require_admin(
    user=Depends(get_current_user)
):

    if user.get("role") != "admin":

        raise HTTPException(
            status_code=403,
            detail="Admin access required"
        )

    return user


# =====================================
# SIGNUP API
# =====================================

@router.post("/signup")
def signup(data: SignupRequest):

    name = data.name.strip()

    email = str(data.email).strip().lower()

    if not name:

        raise HTTPException(
            status_code=400,
            detail="Name is required"
        )

    if users_collection.find_one({"email": email}):

        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )

    user = {
        "name": name,
        "email": email,

        "password": password_hash.hash(data.password),

        # Public signup can never create admin
        "role": "user",

        "created_at": datetime.now(timezone.utc).isoformat()
    }

    try:

        result = users_collection.insert_one(user)

    except DuplicateKeyError:

        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )

    except PyMongoError:

        raise HTTPException(
            status_code=500,
            detail="Unable to create account. Please try again."
        )

    token = create_access_token(
        str(result.inserted_id),
        "user"
    )

    return {
        "message": "Signup successful",

        "access_token": token,

        "token_type": "bearer",

        "user": {
            "name": name,
            "email": email,
            "role": "user"
        }
    }


# =====================================
# LOGIN API
# =====================================

@router.post("/login")
def login(data: LoginRequest):

    email = str(data.email).strip().lower()

    user = users_collection.find_one({
        "email": email
    })

    if not user:

        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    stored_password = user.get("password")

    if not stored_password or not password_hash.verify(
        data.password,
        stored_password
    ):

        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    role = user.get("role", "user")

    token = create_access_token(
        str(user["_id"]),
        role
    )

    return {
        "message": "Login successful",

        "access_token": token,

        "token_type": "bearer",

        "user": {
            "name": user.get("name", "Unknown"),
            "email": email,
            "role": role
        }
    }


# =====================================
# CURRENT USER API
# =====================================

@router.get("/me")
def get_my_profile(
    user=Depends(get_current_user)
):

    return {
        "name": user["name"],
        "email": user["email"],
        "role": user["role"]
    }


# =====================================
# ADMIN TEST API
# =====================================

@router.get("/admin-check")
def admin_check(
    admin=Depends(require_admin)
):

    return {
        "message": "Admin access verified successfully!",

        "admin": admin["name"],

        "role": admin["role"]
    }
