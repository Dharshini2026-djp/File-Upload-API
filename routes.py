# =============================================================================
# routes.py — All API Route Definitions
# =============================================================================
# This file defines all 5 API endpoints using a Flask Blueprint.
#
# Endpoints:
#   POST   /upload-file              — Upload a file with user_id
#   GET    /files/<user_id>          — Get all file metadata for a user
#   GET    /file/<file_id>           — View or download a specific file
#   PUT    /update-file/<file_id>    — Replace an uploaded file
#   DELETE /delete-file/<file_id>    — Delete a file from storage and DB
# =============================================================================

import os
import uuid
from flask import Blueprint, request, jsonify, send_from_directory, current_app
from werkzeug.utils import secure_filename
from bson import ObjectId

from models import (
    create_file_metadata,
    get_file_by_id,
    get_files_by_user,
    delete_file_by_id,
    serialize_document,
    upsert_user
)

# -----------------------------------------------------------------------------
# Blueprint Setup
# A Blueprint is a way to organize routes. We register it in app.py.
# -----------------------------------------------------------------------------
file_routes = Blueprint("file_routes", __name__)


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def allowed_file(filename: str) -> bool:
    """
    Checks if the uploaded file has an allowed extension.

    A valid filename must:
      1. Contain a dot (.)
      2. Have an extension in the ALLOWED_EXTENSIONS set

    Examples:
        "photo.jpg"  → True
        "image.png"  → True
        "virus.exe"  → False
        "noextension"→ False
    """
    allowed = current_app.config["ALLOWED_EXTENSIONS"]
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed


def get_file_extension(filename: str) -> str:
    """Returns the lowercase file extension (e.g., 'jpg', 'png')."""
    return filename.rsplit(".", 1)[1].lower()


def build_file_url(file_id: str) -> str:
    """
    Builds the full URL for accessing an uploaded file.
    This URL corresponds to the GET /file/<file_id> endpoint.

    In production, you'd replace localhost:5000 with your actual domain.
    """
    return f"http://localhost:5000/file/{file_id}"


def handle_file_upload(file, user_id: str, db, upload_folder: str) -> dict:
    """
    Shared logic for both upload and update operations.

    Steps:
        1. Validate the file (type and size)
        2. Generate a unique filename using UUID
        3. Save the file to the uploads/ folder
        4. Return file metadata ready for MongoDB insertion

    Returns:
        A tuple: (metadata_dict, error_response_dict, http_status_code)
        On success: (metadata, None, None)
        On failure: (None, error_dict, status_code)
    """
    # Check that a file was actually included in the request
    if not file or file.filename == "":
        return None, {"success": False, "error": "No file provided in the request."}, 400

    # Check file type
    if not allowed_file(file.filename):
        return None, {
            "success": False,
            "error": "Invalid file type. Only .jpg, .jpeg, and .png files are accepted."
        }, 400

    # Check file size
    # We read the file into memory to check size, then reset the stream pointer
    file.seek(0, os.SEEK_END)       # Move pointer to end of file
    file_size = file.tell()          # Position at end = size in bytes
    file.seek(0)                     # Reset pointer to beginning for saving

    max_size = current_app.config["MAX_CONTENT_LENGTH"]
    if file_size > max_size:
        return None, {
            "success": False,
            "error": f"File too large. Maximum allowed size is 5MB. Your file is {round(file_size / (1024 * 1024), 2)}MB."
        }, 413

    # Sanitize the original filename to prevent directory traversal attacks
    original_name = secure_filename(file.filename)
    extension = get_file_extension(original_name)

    # Generate a unique filename using UUID to prevent collisions
    # e.g., "a3f9b2c1-4d5e-6f7a-8b9c-0d1e2f3a4b5c.jpg"
    unique_filename = f"{uuid.uuid4()}.{extension}"

    # Save the file to the uploads folder
    save_path = os.path.join(upload_folder, unique_filename)
    file.save(save_path)

    # Determine the MIME type for metadata
    mime_types = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png"
    }
    file_type = mime_types.get(extension, f"image/{extension}")

    # Build the metadata (file_url will be updated after we have the _id)
    metadata = create_file_metadata(
        user_id=user_id,
        file_name=unique_filename,
        file_type=file_type,
        file_size=file_size,
        file_url=""  # Placeholder — updated after MongoDB insert
    )

    return metadata, unique_filename, save_path


# =============================================================================
# ROUTE 1: POST /upload-file
# =============================================================================

@file_routes.route("/upload-file", methods=["POST"])
def upload_file():
    """
    Upload a new image file and associate it with a user.

    Request (multipart/form-data):
        - file     (file field) — The image file to upload
        - user_id  (text field) — The ID of the uploader
        - username (text field) — Optional. Username for auto-creating a user
        - email    (text field) — Optional. Email for auto-creating a user

    Response (200 OK):
        {
            "success": true,
            "message": "File uploaded successfully.",
            "data": {
                "file_id": "64f1a2b3c4d5e6f7a8b9c0d1",
                "user_id": "user_001",
                "file_name": "a3f9b2c1.jpg",
                "file_type": "image/jpeg",
                "file_size": 204800,
                "upload_date": "2024-01-15T10:30:00",
                "file_url": "http://localhost:5000/file/64f1a2b3c4d5e6f7a8b9c0d1"
            }
        }
    """
    db = current_app.db
    upload_folder = current_app.config["UPLOAD_FOLDER"]

    # -------------------------
    # 1. Validate user_id
    # -------------------------
    user_id = request.form.get("user_id", "").strip()
    if not user_id:
        return jsonify({"success": False, "error": "user_id is required."}), 400

    # -------------------------
    # 2. Validate file presence
    # -------------------------
    if "file" not in request.files:
        return jsonify({"success": False, "error": "No file field found in the request. Use key 'file'."}), 400

    file = request.files["file"]

    # -------------------------
    # 3. Process the file upload
    # -------------------------
    metadata, unique_filename_or_error, save_path_or_code = handle_file_upload(
        file, user_id, db, upload_folder
    )

    # handle_file_upload returns (None, error_dict, status_code) on failure
    if metadata is None:
        return jsonify(unique_filename_or_error), save_path_or_code

    # -------------------------
    # 4. Save metadata to MongoDB
    # -------------------------
    try:
        result = db.files.insert_one(metadata)
        file_id = str(result.inserted_id)

        # Now that we have the _id, build and update the file_url
        file_url = build_file_url(file_id)
        db.files.update_one(
            {"_id": result.inserted_id},
            {"$set": {"file_url": file_url}}
        )
        metadata["file_url"] = file_url

    except Exception as e:
        # If DB insert fails, clean up the saved file to avoid orphaned files
        if os.path.exists(save_path_or_code):
            os.remove(save_path_or_code)
        return jsonify({"success": False, "error": f"Database error: {str(e)}"}), 500

    # -------------------------
    # 5. Auto-create/update user
    # -------------------------
    username = request.form.get("username", user_id)  # Default username = user_id
    email = request.form.get("email", f"{user_id}@example.com")
    upsert_user(db, user_id, username, email)

    # -------------------------
    # 6. Return success response
    # -------------------------
    return jsonify({
        "success": True,
        "message": "File uploaded successfully.",
        "data": serialize_document({**metadata, "_id": result.inserted_id})
    }), 201


# =============================================================================
# ROUTE 2: GET /files/<user_id>
# =============================================================================

@file_routes.route("/files/<user_id>", methods=["GET"])
def get_user_files(user_id: str):
    """
    Retrieve all file metadata for a specific user.

    URL Parameter:
        user_id — The user's ID (e.g., /files/user_001)

    Response (200 OK):
        {
            "success": true,
            "user_id": "user_001",
            "total_files": 2,
            "files": [
                {
                    "file_id": "64f1a2b3...",
                    "file_name": "abc123.jpg",
                    ...
                },
                ...
            ]
        }
    """
    db = current_app.db

    # Fetch all file records for this user
    try:
        files = get_files_by_user(db, user_id)
    except Exception as e:
        return jsonify({"success": False, "error": f"Database error: {str(e)}"}), 500

    # Serialize each document (convert ObjectId, datetime → strings)
    serialized_files = [serialize_document(f) for f in files]

    return jsonify({
        "success": True,
        "user_id": user_id,
        "total_files": len(serialized_files),
        "files": serialized_files
    }), 200


# =============================================================================
# ROUTE 3: GET /file/<file_id>
# =============================================================================

@file_routes.route("/file/<file_id>", methods=["GET"])
def serve_file(file_id: str):
    """
    View or download a specific uploaded file by its ID.

    URL Parameter:
        file_id — The MongoDB ObjectId of the file

    Query Parameter (optional):
        ?download=true — Forces browser to download instead of preview

    This endpoint uses Flask's send_from_directory() to serve the actual
    file bytes from the uploads/ folder.

    Response:
        - The raw image file (with correct Content-Type header)
        - OR: 404 JSON error if file not found
    """
    db = current_app.db
    upload_folder = current_app.config["UPLOAD_FOLDER"]

    # -------------------------
    # 1. Look up file metadata in MongoDB
    # -------------------------
    file_doc = get_file_by_id(db, file_id)
    if file_doc is None:
        return jsonify({
            "success": False,
            "error": f"File with ID '{file_id}' not found."
        }), 404

    # -------------------------
    # 2. Check the file exists on disk
    # -------------------------
    file_name = file_doc["file_name"]
    file_path = os.path.join(upload_folder, file_name)

    if not os.path.exists(file_path):
        return jsonify({
            "success": False,
            "error": "File record found in database but the file is missing from storage."
        }), 404

    # -------------------------
    # 3. Serve the file
    # -------------------------
    # ?download=true forces the browser to download; otherwise it previews inline
    as_attachment = request.args.get("download", "false").lower() == "true"

    return send_from_directory(
        upload_folder,
        file_name,
        as_attachment=as_attachment
    )


# =============================================================================
# ROUTE 4: PUT /update-file/<file_id>
# =============================================================================

@file_routes.route("/update-file/<file_id>", methods=["PUT"])
def update_file(file_id: str):
    """
    Replace an existing uploaded file with a new one.
    The old file is deleted from disk and the metadata is updated in MongoDB.

    URL Parameter:
        file_id — The MongoDB ObjectId of the file to replace

    Request (multipart/form-data):
        - file    (file field) — The new image file
        - user_id (text field) — Must match the original uploader's user_id

    Response (200 OK):
        {
            "success": true,
            "message": "File updated successfully.",
            "data": { ...updated metadata... }
        }
    """
    db = current_app.db
    upload_folder = current_app.config["UPLOAD_FOLDER"]

    # -------------------------
    # 1. Validate file_id and fetch existing record
    # -------------------------
    existing_doc = get_file_by_id(db, file_id)
    if existing_doc is None:
        return jsonify({
            "success": False,
            "error": f"File with ID '{file_id}' not found."
        }), 404

    # -------------------------
    # 2. Validate user_id ownership
    # -------------------------
    user_id = request.form.get("user_id", "").strip()
    if not user_id:
        return jsonify({"success": False, "error": "user_id is required."}), 400

    if existing_doc["user_id"] != user_id:
        return jsonify({
            "success": False,
            "error": "Permission denied. You can only update your own files."
        }), 403

    # -------------------------
    # 3. Validate new file
    # -------------------------
    if "file" not in request.files:
        return jsonify({"success": False, "error": "No file field found. Use key 'file'."}), 400

    new_file = request.files["file"]
    new_metadata, new_filename_or_error, new_save_path_or_code = handle_file_upload(
        new_file, user_id, db, upload_folder
    )

    if new_metadata is None:
        return jsonify(new_filename_or_error), new_save_path_or_code

    # -------------------------
    # 4. Delete old file from disk
    # -------------------------
    old_file_path = os.path.join(upload_folder, existing_doc["file_name"])
    if os.path.exists(old_file_path):
        os.remove(old_file_path)

    # -------------------------
    # 5. Update metadata in MongoDB
    # -------------------------
    try:
        file_url = build_file_url(file_id)
        update_fields = {
            "file_name": new_metadata["file_name"],
            "file_type": new_metadata["file_type"],
            "file_size": new_metadata["file_size"],
            "upload_date": new_metadata["upload_date"],
            "file_url": file_url
        }

        db.files.update_one(
            {"_id": ObjectId(file_id)},
            {"$set": update_fields}
        )

        # Fetch updated document to return in response
        updated_doc = get_file_by_id(db, file_id)

    except Exception as e:
        return jsonify({"success": False, "error": f"Database error: {str(e)}"}), 500

    return jsonify({
        "success": True,
        "message": "File updated successfully.",
        "data": serialize_document(updated_doc)
    }), 200


# =============================================================================
# ROUTE 5: DELETE /delete-file/<file_id>
# =============================================================================

@file_routes.route("/delete-file/<file_id>", methods=["DELETE"])
def delete_file(file_id: str):
    """
    Delete a file from disk storage and remove its metadata from MongoDB.

    URL Parameter:
        file_id — The MongoDB ObjectId of the file to delete

    Request Body (JSON):
        { "user_id": "user_001" }

    Response (200 OK):
        {
            "success": true,
            "message": "File deleted successfully.",
            "file_id": "64f1a2b3..."
        }
    """
    db = current_app.db
    upload_folder = current_app.config["UPLOAD_FOLDER"]

    # -------------------------
    # 1. Find the file record
    # -------------------------
    file_doc = get_file_by_id(db, file_id)
    if file_doc is None:
        return jsonify({
            "success": False,
            "error": f"File with ID '{file_id}' not found."
        }), 404

    # -------------------------
    # 2. Validate ownership via user_id in request body
    # -------------------------
    body = request.get_json(silent=True) or {}
    user_id = body.get("user_id", "").strip()

    if not user_id:
        return jsonify({"success": False, "error": "user_id is required in the request body."}), 400

    if file_doc["user_id"] != user_id:
        return jsonify({
            "success": False,
            "error": "Permission denied. You can only delete your own files."
        }), 403

    # -------------------------
    # 3. Delete file from disk
    # -------------------------
    file_path = os.path.join(upload_folder, file_doc["file_name"])
    if os.path.exists(file_path):
        os.remove(file_path)

    # -------------------------
    # 4. Delete metadata from MongoDB
    # -------------------------
    try:
        deleted = delete_file_by_id(db, file_id)
        if not deleted:
            return jsonify({"success": False, "error": "Failed to delete file record from database."}), 500
    except Exception as e:
        return jsonify({"success": False, "error": f"Database error: {str(e)}"}), 500

    return jsonify({
        "success": True,
        "message": "File deleted successfully.",
        "file_id": file_id
    }), 200


# =============================================================================
# ERROR HANDLERS
# =============================================================================

@file_routes.app_errorhandler(413)
def file_too_large(e):
    """
    Flask automatically raises a 413 error when a file exceeds MAX_CONTENT_LENGTH.
    This handler converts that into a clean JSON response.
    """
    return jsonify({
        "success": False,
        "error": "File too large. Maximum allowed size is 5MB."
    }), 413


@file_routes.app_errorhandler(404)
def not_found(e):
    """Handles requests to routes that don't exist."""
    return jsonify({
        "success": False,
        "error": "The requested endpoint does not exist."
    }), 404


@file_routes.app_errorhandler(405)
def method_not_allowed(e):
    """Handles wrong HTTP methods (e.g., GET on a POST-only route)."""
    return jsonify({
        "success": False,
        "error": "HTTP method not allowed for this endpoint."
    }), 405
