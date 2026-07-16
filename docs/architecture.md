# Architecture Overview

## Components
- FastAPI application serving REST and WebSocket endpoints
- SQLAlchemy ORM with SQLite by default and PostgreSQL-ready configuration
- JWT-based authentication and role-based authorization
- Redis-backed caching and Celery background jobs
- WebSocket channels for inventory, alerts, and transfers

## Flow
1. Client authenticates through /auth endpoints and receives JWT tokens.
2. Protected routes use dependency-based role checks.
3. Inventory and procurement operations update SQLAlchemy models and emit cache invalidation and WebSocket events.
4. Celery tasks run scheduled jobs such as alert generation and reconciliation.
