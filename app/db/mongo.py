"""Manage the shared MongoDB client for gateway keys and request analytics."""

import os
from motor.motor_asyncio import AsyncIOMotorClient

DEFAULT_MONGO_URL = "mongodb://mongodb:27017/llm_gateway_db"

class MongoDB:
    client: AsyncIOMotorClient = None
    db = None

db_helper = MongoDB()

async def connect_to_mongo():
    mongo_url = os.getenv("MONGODB_URL", DEFAULT_MONGO_URL)

    db_helper.client = AsyncIOMotorClient(
        mongo_url,
        serverSelectionTimeoutMS=5000
    )
    db_helper.db = db_helper.client.get_default_database()
    print("✅ Async MongoDB Client Initialized Successfully!")

async def close_mongo_connection():
    if db_helper.client:
        db_helper.client.close()
        print("❌ MongoDB connection closed.")
