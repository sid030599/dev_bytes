# Idempotent Webhook Processor

A robust backend service that processes webhooks idempotently, ensuring that events with the same `event_id` are only processed once, even when received multiple times due to retries, network issues, or system failures.

## Features

- **Idempotent Processing**: Events with the same `event_id` are processed only once
- **Duplicate Detection**: Automatically detects and handles duplicate webhook deliveries
- **Retry Tracking**: Tracks retry attempts for monitoring and debugging
- **Race Condition Handling**: Safely handles concurrent requests for the same event
- **Local Storage**: Uses SQLite for persistent event tracking (no external dependencies)
- **Health Checks**: Built-in health check endpoints for monitoring

## Architecture

### Design Choices

1. **FastAPI Framework**: 
   - Modern, async Python web framework
   - Built-in request validation with Pydantic
   - Automatic API documentation
   - High performance for concurrent requests

2. **SQLite Database**:
   - No external dependencies (runs locally)
   - ACID-compliant for data integrity
   - Persistent storage across container restarts
   - Suitable for single-instance deployments

3. **Idempotency Strategy**:
   - **Primary Key Constraint**: Uses `event_id` as primary key to prevent duplicates at database level
   - **Pre-check**: Checks if event exists before processing to avoid unnecessary work
   - **Race Condition Handling**: Catches `IntegrityError` to handle concurrent requests
   - **Retry Tracking**: Increments retry count for duplicate events for observability

4. **Error Handling**:
   - Graceful handling of duplicate events (returns success with duplicate flag)
   - Proper error responses for invalid requests
   - Database transaction management with rollback on errors

### Data Flow

```
Webhook Request → Validation → Idempotency Check → Process or Return Duplicate → Store Result
```

1. **Request Validation**: Pydantic validates the incoming webhook payload
2. **Idempotency Check**: Query database for existing `event_id`
3. **Processing Decision**:
   - If duplicate: Return existing record, increment retry count
   - If new: Process event, store in database
4. **Response**: Return status with processing details

### Database Schema

```sql
processed_events (
    event_id TEXT PRIMARY KEY,      -- Unique event identifier
    payload TEXT NOT NULL,           -- Event payload data
    processed_at TIMESTAMP NOT NULL, -- When event was first processed
    status TEXT NOT NULL,            -- Processing status
    retry_count INTEGER DEFAULT 0,   -- Number of duplicate attempts
    last_attempt_at TIMESTAMP        -- Last time event was received
)
```

## How to Build

### Prerequisites

- Docker installed on your system
- Docker Compose (optional, for easier management)

### Build the Docker Image

```bash
docker build -t webhook-processor .
```

This will:
- Pull Python 3.11 slim base image
- Install Python dependencies
- Copy application code
- Set up the container

## How to Run

### Using Docker

```bash
docker run -d \
  --name webhook-processor \
  -p 8080:8080 \
  -v webhook-data:/app/data \
  webhook-processor
```

The `-v webhook-data:/app/data` flag creates a named volume to persist the SQLite database across container restarts.

### Using Docker Compose (Optional)

Create a `docker-compose.yml` file:

```yaml
version: '3.8'

services:
  webhook-processor:
    build: .
    ports:
      - "8080:8080"
    volumes:
      - webhook-data:/app/data
    restart: unless-stopped

volumes:
  webhook-data:
```

Then run:

```bash
docker-compose up -d
```

### Verify the Service

Check if the service is running:

**Bash/Linux/Mac:**
```bash
curl http://localhost:8080/health
```

**PowerShell:**
```powershell
Invoke-RestMethod -Uri http://localhost:8080/health
```

**Or using curl.exe (if available):**
```powershell
curl.exe http://localhost:8080/health
```

Expected response:
```json
{"status": "healthy", "database": "connected"}
```

## How to Trigger the Core Functionality

### Test Idempotent Processing

The core functionality is the idempotent webhook processing. Test it with:

**Bash/Linux/Mac:**
```bash
curl -X POST http://localhost:8080/webhook \
  -H "Content-Type: application/json" \
  -d '{"event_id":"evt-123","payload":"test"}'
```

**PowerShell:**
```powershell
$body = @{event_id='evt-123';payload='test'} | ConvertTo-Json
Invoke-RestMethod -Uri http://localhost:8080/webhook -Method POST -ContentType 'application/json' -Body $body
```

**Or using curl.exe (if available):**
```powershell
curl.exe -X POST http://localhost:8080/webhook `
  -H "Content-Type: application/json" `
  -d '{\"event_id\":\"evt-123\",\"payload\":\"test\"}'
```

**First Request Response:**
```json
{
  "status": "success",
  "message": "Event evt-123 processed successfully",
  "event_id": "evt-123",
  "processed_at": "2024-01-15T10:30:45.123456",
  "is_duplicate": false
}
```

**Subsequent Requests (Same event_id):**
```json
{
  "status": "duplicate",
  "message": "Event evt-123 was already processed",
  "event_id": "evt-123",
  "processed_at": "2024-01-15T10:30:45.123456",
  "is_duplicate": true
}
```

### Test Multiple Times

Run the same command multiple times to verify idempotency:

**Bash/Linux/Mac:**
```bash
# Run 5 times with the same event_id
for i in {1..5}; do
  curl -X POST http://localhost:8080/webhook \
    -H "Content-Type: application/json" \
    -d '{"event_id":"evt-123","payload":"test"}'
  echo ""
done
```

**PowerShell:**
```powershell
# Run 5 times with the same event_id
$body = @{event_id='evt-123';payload='test'} | ConvertTo-Json
1..5 | ForEach-Object {
  Invoke-RestMethod -Uri http://localhost:8080/webhook -Method POST -ContentType 'application/json' -Body $body
  Write-Host ""
}
```

Only the first request will process the event; subsequent requests will be marked as duplicates.

### Check Event Status

Query the status of a processed event:

**Bash/Linux/Mac:**
```bash
curl http://localhost:8080/events/evt-123
```

**PowerShell:**
```powershell
Invoke-RestMethod -Uri http://localhost:8080/events/evt-123
```

### Test with Different Events

**Bash/Linux/Mac:**
```bash
curl -X POST http://localhost:8080/webhook \
  -H "Content-Type: application/json" \
  -d '{"event_id":"evt-456","payload":"different event"}'
```

**PowerShell:**
```powershell
$body = @{event_id='evt-456';payload='different event'} | ConvertTo-Json
Invoke-RestMethod -Uri http://localhost:8080/webhook -Method POST -ContentType 'application/json' -Body $body
```

## API Endpoints

### `POST /webhook`
Process a webhook event idempotently.

**Request Body:**
```json
{
  "event_id": "string (required)",
  "payload": "string (required)"
}
```

**Response:**
```json
{
  "status": "success" | "duplicate",
  "message": "string",
  "event_id": "string",
  "processed_at": "ISO timestamp",
  "is_duplicate": boolean
}
```

### `GET /health`
Health check endpoint.

**Response:**
```json
{
  "status": "healthy" | "unhealthy",
  "database": "connected" | "error"
}
```

### `GET /events/{event_id}`
Get the status of a processed event.

**Response:**
```json
{
  "event_id": "string",
  "payload": "string",
  "processed_at": "ISO timestamp",
  "status": "string",
  "retry_count": integer
}
```

### `GET /`
Service information endpoint.

## Testing Scenarios

### Scenario 1: Normal Processing
1. Send webhook with new `event_id`
2. Event is processed and stored
3. Response indicates success

### Scenario 2: Duplicate Detection
1. Send webhook with existing `event_id`
2. Event is detected as duplicate
3. Response indicates duplicate, retry count incremented

### Scenario 3: Concurrent Requests
1. Send multiple requests with same `event_id` simultaneously
2. Database primary key constraint prevents duplicates
3. Race conditions are handled gracefully

### Scenario 4: Partial Failures
1. If processing fails, transaction is rolled back
2. Event is not marked as processed
3. Retry can be attempted

## Monitoring and Debugging

- Check service logs: `docker logs webhook-processor`
- Monitor health: `curl http://localhost:8080/health`
- Query event status: `curl http://localhost:8080/events/{event_id}`
- Access API docs: `http://localhost:8080/docs` (FastAPI auto-generated)

## Limitations and Future Enhancements

### Current Limitations
- Single-instance only (SQLite doesn't support multi-instance)
- No built-in retry mechanism for failed processing (relies on external system retries)
- In-memory processing (no background job queue)

### Potential Enhancements
- Add Redis for distributed idempotency tracking
- Implement background job processing with retry logic
- Add metrics and observability (Prometheus, etc.)
- Support for webhook signature verification
- Rate limiting and throttling

## Troubleshooting

### Service won't start
- Check Docker is running: `docker ps`
- Check port 8080 is available: 
  - **Linux/Mac:** `netstat -an | grep 8080`
  - **PowerShell:** `netstat -an | Select-String "8080"`
- View logs: `docker logs webhook-processor`

### Database issues
- Database is stored in `/app/data` volume
- Remove volume to reset: `docker volume rm webhook-data`
- Check volume exists: `docker volume ls`

### Connection refused
- Ensure container is running: `docker ps`
- Check port mapping: `docker port webhook-processor`
- Verify firewall settings

## License

This project is provided as-is for demonstration purposes.

