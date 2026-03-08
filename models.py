# =============================================================================
# models.py — User Model and MongoDB Helper Functions
# =============================================================================
# This file defines:
#   1. The User model structure (as a Python dict + helper functions)
#   2. The File Metadata schema
#   3. Helper functions for database operations
#
# We use PyMongo directly (no ODM like MongoEngine) to keep things simple
# and transparent — great for learning and internship projects.
# =============================================================================

from datetime import datetime
from bson import ObjectId


# =============================================================================
# USER MODEL
# =============================================================================

def create_user_document(user_id: str, username: str, email: str) -> dict:
    """
    Returns a dictionary representing a User document for MongoDB.

    Fields:
        user_id   (str)  — A custom identifier for the user (e.g., "user_001")
        username  (str)  — The display name of the user
        email     (str)  — The user's email address
        created_at (datetime) — Auto-set to current UTC time

    Example:
        {
            "user_id": "user_001",
            "username": "john_doe",
            "email": "john@example.com",
            "created_at": "2024-01-15T10:30:00"
        }
    """
    return {
        "user_id": user_id,
        "username": username,
        "email": email,
        "created_at": datetime.utcnow()
    }


def get_user_by_id(db, user_id: str) -> dict | None:
    """
    Fetches a user document from MongoDB by user_id.

    Args:
        db      — The PyMongo database object (from app.db)
        user_id — The custom user_id string to search for

    Returns:
        A user document dict, or None if not found.
    """
    return db.users.find_one({"user_id": user_id})


def upsert_user(db, user_id: str, username: str, email: str) -> dict:
    """
    Creates a user if they don't exist, or returns the existing one.
    This is called "upsert" — update + insert.

    This is useful because in this project, users are created implicitly
    when they upload a file (no separate registration endpoint needed).

    Args:
        db       — PyMongo database object
        user_id  — Unique user identifier
        username — User's display name
        email    — User's email

    Returns:
        The existing or newly created user document.
    """
    existing = get_user_by_id(db, user_id)
    if existing:
        return existing

    # User doesn't exist — create a new one
    new_user = create_user_document(user_id, username, email)
    db.users.insert_one(new_user)
    return new_user


# =============================================================================
# FILE METADATA MODEL
# =============================================================================

def create_file_metadata(
    user_id: str,
    file_name: str,
    file_type: str,
    file_size: int,
    file_url: str
) -> dict:
    """
    Returns a dictionary representing a FileMetadata document for MongoDB.

    Fields:
        user_id     (str)  — The ID of the user who uploaded the file
        file_name   (str)  — The sanitized filename as stored on disk
        file_type   (str)  — MIME type or extension (e.g., "image/jpeg")
        file_size   (int)  — File size in bytes
        upload_date (datetime) — Auto-set to current UTC time
        file_url    (str)  — The URL to access/download the file

    Example:
        {
            "user_id": "user_001",
            "file_name": "abc123_photo.jpg",
            "file_type": "image/jpeg",
            "file_size": 204800,
            "upload_date": "2024-01-15T10:30:00",
            "file_url": "http://localhost:5000/file/64f1a2b3c4d5e6f7a8b9c0d1"
        }
    """
    return {
        "user_id": user_id,
        "file_name": file_name,
        "file_type": file_type,
        "file_size": file_size,
        "upload_date": datetime.utcnow(),
        "file_url": file_url  # Will be updated after the DB insert gives us an _id
    }


def get_file_by_id(db, file_id: str) -> dict | None:
    """
    Fetches a single file metadata document by its MongoDB ObjectId.

    Args:
        db      — PyMongo database object
        file_id — The MongoDB ObjectId string (24-character hex)

    Returns:
        A file metadata document dict, or None if not found.
    """
    try:
        object_id = ObjectId(file_id)
    except Exception:
        # If the ID format is invalid, return None instead of crashing
        return None

    return db.files.find_one({"_id": object_id})


def get_files_by_user(db, user_id: str) -> list:
    """
    Fetches all file metadata documents belonging to a specific user.

    Args:
        db      — PyMongo database object
        user_id — The user's custom ID

    Returns:
        A list of file metadata documents (may be empty).
    """
    files = db.files.find({"user_id": user_id})
    return list(files)


def delete_file_by_id(db, file_id: str) -> bool:
    """
    Deletes a file metadata document from MongoDB by its ObjectId.

    Args:
        db      — PyMongo database object
        file_id — The MongoDB ObjectId string

    Returns:
        True if a document was deleted, False if nothing was found.
    """
    try:
        object_id = ObjectId(file_id)
    except Exception:
        return False

    result = db.files.delete_one({"_id": object_id})
    return result.deleted_count > 0


# =============================================================================
# UTILITY: Serialize MongoDB documents for JSON responses
# =============================================================================

def serialize_document(doc: dict) -> dict:
    """
    Converts a MongoDB document to a JSON-serializable dictionary.

    The problem: MongoDB uses ObjectId objects for _id fields, and Python's
    json module can't serialize ObjectId. This function converts them to strings.

    Also converts datetime objects to ISO 8601 strings for clean API responses.

    Args:
        doc — A raw MongoDB document (dict)

    Returns:
        A clean dict safe to return in a JSON response.
    """
    if doc is None:
        return {}

    serialized = {}
    for key, value in doc.items():
        if key == "_id":
            # Convert ObjectId to string
            serialized["file_id"] = str(value)
        elif isinstance(value, ObjectId):
            serialized[key] = str(value)
        elif isinstance(value, datetime):
            # Convert datetime to ISO 8601 string (e.g., "2024-01-15T10:30:00")
            serialized[key] = value.isoformat()
        else:
            serialized[key] = value

    return serialized
