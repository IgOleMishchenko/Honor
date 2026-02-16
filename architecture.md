# Architecture Document for Atomic Accreditation Monitor Assistant (AAMA)

## 1. System Overview

The Atomic Accreditation Monitor Assistant (AAMA) is a local AI assistant for monitoring accredited persons in the mandatory certification system in the field of atomic energy use. It uses a multimodal model Qwen2.5-VL-14b deployed through Ollama with Agentic RAG technology.

## 2. High-Level Architecture

```
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐
│   Frontend      │    │    Backend       │    │      AI         │
│   (Gradio/      │◄──►│   (FastAPI)      │◄──►│   (Ollama)      │
│   React)        │    │                  │    │                 │
└─────────────────┘    └──────────────────┘    └─────────────────┘
                              │
                    ┌─────────┴─────────┐
                    │   Data Layer      │
                    │                   │
            ┌───────┤                   ├───────┐
            │       │                   │       │
    ┌───────▼───────▼───────────────────▼───────▼───────┐
    │               Database Layer                      │
    │                                                   │
    │  PostgreSQL     ChromaDB      MinIO     Redis    │
    │                                                     │
    └─────────────────────────────────────────────────────┘
```

## 3. Microservices Architecture

### 3.1 Core Services
- **Document Management Service**: Handles document upload, parsing, and storage
- **Knowledge Base Service**: Manages vector database and RAG functionality
- **AI Orchestration Service**: Coordinates LLM interactions and agent workflows
- **Analysis Engine Service**: Implements compliance checking, anomaly detection
- **Document Generation Service**: Creates reports, conclusions, and orders
- **User Management Service**: Handles authentication, authorization, RBAC
- **Notification Service**: Manages alerts and notifications

### 3.2 Supporting Infrastructure
- **Message Queue**: Celery + Redis for asynchronous tasks
- **Monitoring**: Prometheus + Grafana for system metrics
- **Logging**: Centralized logging with structured data

## 4. Technical Stack Mapping

| Layer | Technology | Purpose |
|-------|------------|---------|
| Frontend | Gradio/React + TypeScript | User interface |
| Backend | FastAPI + SQLAlchemy | API and business logic |
| AI/ML | Ollama + Qwen2.5-VL-14b + LangChain | LLM orchestration |
| Vector DB | ChromaDB/Qdrant | Semantic search |
| Relational DB | PostgreSQL | Structured data storage |
| File Storage | MinIO | Document storage |
| Message Queue | Celery + Redis | Task processing |
| Containerization | Docker + Docker Compose | Deployment |

## 5. Security Considerations

- Local deployment in isolated network
- Authentication with login/password
- Role-based access control (RBAC)
- Encryption at rest
- Audit logging of all actions

## 6. Performance Requirements

- Chat response time: < 10 seconds
- Report processing time: < 5 minutes (for 50-page docs)
- Document indexing time: < 2 minutes
- Support for 10 concurrent users