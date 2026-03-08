# =============================================================================
# app.py — Flask App Initialization and Configuration
# =============================================================================
# This is the entry point of the application. It sets up Flask, connects to
# MongoDB, configures file upload settings, and registers all routes.
# =============================================================================

import os
from flask import Flask
from flask_cors import CORS
from pymongo import MongoClient
from dotenv import load_dotenv

# Load environment variables from .env file (if present)
load_dotenv()

# -----------------------------------------------------------------------------
# App Factory Function
# -----------------------------------------------------------------------------
def create_app():
    """
    Creates and configures the Flask application.
    Using a factory function is a best practice — it makes the app easier
    to test and configure for different environments (dev, prod, etc.).
    """
    app = Flask(__name__)

    # -------------------------------------------------------------------------
    # Configuration
    # -------------------------------------------------------------------------

    # Folder where uploaded files will be saved on the server
    UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), "uploads")

    # Only allow these image file types
    ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png"}

    # Maximum file size: 5MB (in bytes)
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5MB

    app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
    app.config["ALLOWED_EXTENSIONS"] = ALLOWED_EXTENSIONS
    app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH

    # MongoDB connection string — defaults to local MongoDB
    app.config["MONGO_URI"] = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
    app.config["MONGO_DB_NAME"] = os.getenv("MONGO_DB_NAME", "file_upload_db")

    # -------------------------------------------------------------------------
    # Create the uploads directory if it doesn't exist
    # -------------------------------------------------------------------------
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)

    # -------------------------------------------------------------------------
    # Enable CORS (Cross-Origin Resource Sharing)
    # This allows the API to be called from different origins (e.g., a frontend
    # running on a different port). Important for development and integration.
    # -------------------------------------------------------------------------
    CORS(app)

    # -------------------------------------------------------------------------
    # Connect to MongoDB
    # -------------------------------------------------------------------------
    try:
        client = MongoClient(app.config["MONGO_URI"])
        db = client[app.config["MONGO_DB_NAME"]]

        # Attach the db object to the app so routes can access it via current_app
        app.db = db

        print(f"✅ Connected to MongoDB: {app.config['MONGO_DB_NAME']}")
    except Exception as e:
        print(f"❌ Failed to connect to MongoDB: {e}")
        raise

    # -------------------------------------------------------------------------
    # Register Blueprints (Routes)
    # -------------------------------------------------------------------------
    # Import here to avoid circular imports
    from routes import file_routes
    app.register_blueprint(file_routes)

    return app


# -----------------------------------------------------------------------------
# Run the App
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    app = create_app()
    # debug=True enables hot-reloading and detailed error messages.
    # NEVER use debug=True in production!
    app.run(debug=True, host="0.0.0.0", port=5000)
