"""MongoDB Atlas async connection management."""

import logging
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo.errors import PyMongoError

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_client: Optional[AsyncIOMotorClient] = None
_database: Optional[AsyncIOMotorDatabase] = None

_PLACEHOLDER_MARKERS = ("<username>", "<password>", "<cluster-url>")
USERS_COLLECTION_NAME = "users"
USAGE_COLLECTION_NAME = "usage_records"
RECOMMENDATIONS_COLLECTION_NAME = "recommendations"
GOALS_COLLECTION_NAME = "goals"
DATASET_IMPORTS_COLLECTION_NAME = "dataset_imports"
REPORT_HISTORY_COLLECTION_NAME = "report_history"
ANOMALY_ACKS_COLLECTION_NAME = "anomaly_acknowledgements"
NOTIFICATION_READS_COLLECTION_NAME = "notification_reads"
ORGANIZATIONS_COLLECTION_NAME = "organizations"
HOUSEHOLD_PROFILES_COLLECTION_NAME = "household_profiles"
UPLOADED_DOCUMENTS_COLLECTION_NAME = "uploaded_documents"
EXTRACTED_CONSUMPTION_COLLECTION_NAME = "extracted_consumption"
MONTHLY_REPORTS_COLLECTION_NAME = "monthly_reports"
EMISSION_FACTORS_COLLECTION_NAME = "emission_factors"
THRESHOLD_CONFIGURATIONS_COLLECTION_NAME = "threshold_configurations"
HOUSEHOLD_BENCHMARKS_COLLECTION_NAME = "household_benchmarks"
EMISSION_CALCULATIONS_COLLECTION_NAME = "emission_calculations"
HISTORICAL_CONSUMPTION_COLLECTION_NAME = "historical_consumption"
WORKSPACES_COLLECTION_NAME = "workspaces"


def _is_uri_configured(uri: str) -> bool:
    """Return True if a non-placeholder MongoDB URI is configured."""
    stripped = (uri or "").strip()
    if not stripped:
        return False
    return not any(marker in stripped for marker in _PLACEHOLDER_MARKERS)


async def ensure_indexes(database: AsyncIOMotorDatabase) -> None:
    """Create indexes required for users and usage history queries."""
    users_collection = database[USERS_COLLECTION_NAME]
    await users_collection.create_index("email", unique=True)

    usage_collection = database[USAGE_COLLECTION_NAME]
    await usage_collection.create_index([("user_id", 1), ("date", -1), ("created_at", -1)])

    recommendations_collection = database[RECOMMENDATIONS_COLLECTION_NAME]
    await recommendations_collection.create_index([("user_id", 1), ("created_at", -1)])

    goals_collection = database[GOALS_COLLECTION_NAME]
    await goals_collection.create_index([("user_id", 1), ("deadline", 1), ("created_at", -1)])

    await database[DATASET_IMPORTS_COLLECTION_NAME].create_index([("user_id", 1), ("created_at", -1)])
    await database[REPORT_HISTORY_COLLECTION_NAME].create_index([("user_id", 1), ("created_at", -1)])
    await database[ANOMALY_ACKS_COLLECTION_NAME].create_index([("user_id", 1), ("anomaly_id", 1)], unique=True)
    await database[NOTIFICATION_READS_COLLECTION_NAME].create_index([("user_id", 1), ("notification_id", 1)], unique=True)

    # Dual-mode Organization & Household indexes
    await database[ORGANIZATIONS_COLLECTION_NAME].create_index("owner_user_id", unique=True)
    await database[HOUSEHOLD_PROFILES_COLLECTION_NAME].create_index("user_id", unique=True)
    await database[UPLOADED_DOCUMENTS_COLLECTION_NAME].create_index([("user_id", 1), ("created_at", -1)])
    await database[UPLOADED_DOCUMENTS_COLLECTION_NAME].create_index([("organization_id", 1), ("reporting_period", -1)])
    await database[EXTRACTED_CONSUMPTION_COLLECTION_NAME].create_index("document_id", unique=True)
    await database[EMISSION_FACTORS_COLLECTION_NAME].create_index([("version", 1), ("resource_type", 1)], unique=True)
    await database[THRESHOLD_CONFIGURATIONS_COLLECTION_NAME].create_index([("organization_id", 1), ("created_at", -1)])
    await database[EMISSION_CALCULATIONS_COLLECTION_NAME].create_index([("user_id", 1), ("reporting_period", -1), ("created_at", -1)])
    await database[EMISSION_CALCULATIONS_COLLECTION_NAME].create_index([("organization_id", 1), ("reporting_period", -1)])
    await database[HISTORICAL_CONSUMPTION_COLLECTION_NAME].create_index([("user_id", 1), ("reporting_period", -1)])
    await database[MONTHLY_REPORTS_COLLECTION_NAME].create_index([("user_id", 1), ("reporting_period", -1)])
    await database[WORKSPACES_COLLECTION_NAME].create_index([("user_id", 1), ("account_type", 1)])


async def connect_to_mongo() -> bool:
    """Initialize the global Motor client and verify connectivity."""
    global _client, _database

    settings = get_settings()
    if not _is_uri_configured(settings.mongodb_uri):
        logger.warning("MongoDB URI is missing or uses placeholders; database disabled.")
        _client = None
        _database = None
        return False

    try:
        client = AsyncIOMotorClient(
            settings.mongodb_uri,
            serverSelectionTimeoutMS=8000,
            connectTimeoutMS=8000,
        )
        await client.admin.command("ping")
        database = client[settings.mongodb_db_name]
        await ensure_indexes(database)
        _client = client
        _database = database
        logger.info("Connected to MongoDB database '%s'.", settings.mongodb_db_name)
        return True
    except PyMongoError as exc:
        logger.error("Failed to connect to MongoDB: %s", type(exc).__name__)
        if "client" in locals():
            client.close()
        _client = None
        _database = None
        return False


async def close_mongo_connection() -> None:
    """Close the global Motor client cleanly."""
    global _client, _database
    if _client is not None:
        _client.close()
        logger.info("Closed MongoDB connection.")
    _client = None
    _database = None


def get_database() -> Optional[AsyncIOMotorDatabase]:
    """Return the active MongoDB database instance, or None if disconnected."""
    return _database


async def ping_database() -> bool:
    """Return True if the active MongoDB connection responds to ping."""
    if _client is None:
        return False
    try:
        await _client.admin.command("ping")
        return True
    except PyMongoError:
        return False
