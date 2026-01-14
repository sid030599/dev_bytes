"""
Idempotent Webhook Processor Service

This service processes webhooks idempotently, ensuring that events with the same
event_id are not processed multiple times, even if the webhook is received multiple
times due to retries or network issues.
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Optional
import sqlite3
import json
import logging
from datetime import datetime
from contextlib import contextmanager
import os

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Idempotent Webhook Processor", version="1.0.0")

# Database file path
DB_PATH = "/app/data/webhook_processor.db"


class WebhookEvent(BaseModel):
    """Webhook event model"""
    event_id: str = Field(..., description="Unique identifier for the event")
    payload: str = Field(..., description="Event payload data")


class WebhookResponse(BaseModel):
    """Response model for webhook processing"""
    status: str
    message: str
    event_id: str
    processed_at: Optional[str] = None
    is_duplicate: bool = False


@contextmanager
def get_db_connection():
    """Context manager for database connections"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def init_database():
    """Initialize the database with required tables"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS processed_events (
                event_id TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                processed_at TIMESTAMP NOT NULL,
                status TEXT NOT NULL,
                retry_count INTEGER DEFAULT 0,
                last_attempt_at TIMESTAMP NOT NULL
            )
        """)
        
        # Create index for faster lookups
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_event_id 
            ON processed_events(event_id)
        """)
        
        logger.info("Database initialized successfully")


def is_event_processed(event_id: str) -> tuple[bool, Optional[dict]]:
    """
    Check if an event has already been processed.
    Returns (is_duplicate, event_record)
    """
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT event_id, payload, processed_at, status, retry_count
                FROM processed_events
                WHERE event_id = ?
            """, (event_id,))
            
            row = cursor.fetchone()
            if row:
                return True, {
                    "event_id": row["event_id"],
                    "payload": row["payload"],
                    "processed_at": row["processed_at"],
                    "status": row["status"],
                    "retry_count": row["retry_count"]
                }
            return False, None
    except Exception as e:
        logger.error(f"Error checking event status: {e}")
        raise


def process_webhook_event(event: WebhookEvent) -> dict:
    """
    Process a webhook event idempotently.
    If the event has been processed before, return the existing record.
    Otherwise, process it and store the result.
    """
    event_id = event.event_id
    current_time = datetime.utcnow().isoformat()
    
    # Check if event already processed (idempotency check)
    is_duplicate, existing_record = is_event_processed(event_id)
    
    if is_duplicate:
        logger.info(f"Duplicate event detected: {event_id} (already processed at {existing_record['processed_at']})")
        
        # Update retry count
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE processed_events
                SET retry_count = retry_count + 1,
                    last_attempt_at = ?
                WHERE event_id = ?
            """, (current_time, event_id))
        
        return {
            "status": "duplicate",
            "message": f"Event {event_id} was already processed",
            "event_id": event_id,
            "processed_at": existing_record["processed_at"],
            "is_duplicate": True,
            "retry_count": existing_record["retry_count"] + 1
        }
    
    # Process new event
    try:
        # Simulate event processing (in real scenario, this would do actual work)
        # For example: send to queue, update database, trigger workflows, etc.
        logger.info(f"Processing new event: {event_id}")
        
        # Store the processed event
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO processed_events 
                (event_id, payload, processed_at, status, retry_count, last_attempt_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                event_id,
                event.payload,
                current_time,
                "processed",
                0,
                current_time
            ))
        
        logger.info(f"Successfully processed event: {event_id}")
        
        return {
            "status": "success",
            "message": f"Event {event_id} processed successfully",
            "event_id": event_id,
            "processed_at": current_time,
            "is_duplicate": False
        }
        
    except sqlite3.IntegrityError:
        # Race condition: event was processed between check and insert
        logger.warning(f"Race condition detected for event: {event_id}, treating as duplicate")
        is_duplicate, existing_record = is_event_processed(event_id)
        return {
            "status": "duplicate",
            "message": f"Event {event_id} was already processed (race condition)",
            "event_id": event_id,
            "processed_at": existing_record["processed_at"] if existing_record else current_time,
            "is_duplicate": True
        }
    except Exception as e:
        logger.error(f"Error processing event {event_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to process event: {str(e)}")


@app.on_event("startup")
async def startup_event():
    """Initialize database on startup"""
    init_database()
    logger.info("Webhook processor service started")


@app.get("/")
async def root():
    """Health check endpoint"""
    return {
        "service": "Idempotent Webhook Processor",
        "status": "running",
        "version": "1.0.0"
    }


@app.get("/health")
async def health():
    """Health check endpoint"""
    try:
        with get_db_connection() as conn:
            conn.execute("SELECT 1")
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}


@app.post("/webhook", response_model=WebhookResponse)
async def process_webhook(event: WebhookEvent):
    """
    Process a webhook event idempotently.
    
    This endpoint ensures that events with the same event_id are only processed once,
    even if the webhook is received multiple times due to retries or network issues.
    
    Args:
        event: Webhook event containing event_id and payload
        
    Returns:
        WebhookResponse with processing status and details
    """
    try:
        result = process_webhook_event(event)
        return WebhookResponse(**result)
    except Exception as e:
        logger.error(f"Error in webhook endpoint: {e}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@app.get("/events/{event_id}")
async def get_event_status(event_id: str):
    """
    Get the status of a processed event.
    Useful for debugging and verification.
    """
    is_duplicate, record = is_event_processed(event_id)
    
    if not is_duplicate:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    
    return {
        "event_id": record["event_id"],
        "payload": record["payload"],
        "processed_at": record["processed_at"],
        "status": record["status"],
        "retry_count": record["retry_count"]
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)

