# Twiggy Genie — System Architecture

Twiggy Genie is a safety-first AI food discovery and ordering platform exposing a remote **Streamable HTTP MCP server** (`/mcp`), a **FastAPI commerce backend** (`/api/*`), and a **React + Vite web concierge** (`/`).

---

## 1. Architecture Diagram

### High-Level Component Flow

```mermaid
flowchart TD
    ExtClient["External MCP Clients (Claude, Cursor, Inspector, Evals)"]
    WebUI["Genie Web App (React + Vite + Tailwind)"]

    subgraph FastAPI["FastAPI Application (backend/app/main.py)"]
        AuthMW["MCP Bearer Auth Middleware (/mcp)"]
        RestAPI["Commerce & Auth REST + SSE API (/api/*)"]
        Dispatcher["Root ASGI Dispatcher (/mcp vs SPA static)"]
        MCP["Official Python MCP Server (mcp_server.py)"]
        Agent["Genie Agent (agent.py: Gemini + Fallback)"]
        Guardrails["Deterministic Guardrails (guardrails.py)"]
        Simulator["Async Order Simulator (simulator.py)"]
    end

    Gemini["Google Gemini API (3.5-flash-lite -> 3.5-flash -> 3.1-flash-lite)"]
    SQLite["SQLite + SQLModel (120 Restaurants, 3,000 Dishes)"]

    ExtClient -->|"POST /mcp (Bearer JWT)"| AuthMW
    AuthMW -->|"Sets ContextVar user_id"| MCP
    WebUI -->|"GET / (SPA)"| Dispatcher
    WebUI -->|"REST / SSE + Bearer JWT"| RestAPI
    RestAPI --> Agent
    Agent -->|"Tool calls + retry/fallback"| Gemini
    Agent -->|"Dispatches per-user MCP tools"| MCP
    MCP -->|"Enforces safety & ETA rules"| Guardrails
    MCP --> SQLite
    RestAPI --> SQLite
    Simulator -->|"Advances order states every 4s"| SQLite
```

### Order Confirmation & Lifecycle Sequence

```mermaid
sequenceDiagram
    participant U as User / MCP Client
    participant A as Genie Agent / /mcp
    participant G as Guardrails (Code)
    participant DB as SQLite DB
    participant S as OrderSimulator

    U->>A: "Order spicy veg dish under ₹300, no peanuts"
    A->>G: Pre-flight prompt-injection check
    A->>DB: search_dishes(city, max_price, min_spice)
    G-->>A: Filter veg_type, allergens, is_open, delivery ETA
    A->>G: add_to_cart(dish_id, qty)
    alt Closed / Diet / Allergen Violation
        G-->>U: Hard BLOCKED (never added)
    else Total > ₹2,000 without re-confirmation
        G-->>U: Require explicit high-value confirmation
    else Safe
        A->>DB: preview_order() -> creates CNF-xxx (10m TTL)
        U-->>A: "Yes" / Approve confirmation_id
        A->>DB: place_order(confirmation_id) -> PLACED
        S->>DB: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    end
```

---

## 2. Data Model

All entities are defined with **SQLModel** in [backend/app/models.py](backend/app/models.py) and seeded idempotently from `backend/seed_data/` (`120` restaurants `R001`–`R120`, `3,000` dishes `D0001`–`D3000`).

```mermaid
erDiagram
    User ||--o{ CartItem : owns
    User ||--o{ Confirmation : requests
    User ||--o{ Order : places
    Restaurant ||--o{ Dish : serves
    Restaurant ||--o{ CartItem : supplies
    Restaurant ||--o{ Order : fulfills
    Dish ||--o{ CartItem : referenced_in

    User {
        int id PK
        string email UK
        string password_hash
        string name
        string address
        string city
        float lat
        float lng
        string diet "veg | jain | eggetarian | nonveg"
        json allergens
        float budget
        int max_eta_minutes
    }

    Restaurant {
        string id PK "R001-R120"
        string name
        string city
        string cuisine
        string description
        float lat
        float lng
        float rating
        string open_hours
        bool is_open
        int price_band "1-4"
    }

    Dish {
        string id PK "D0001-D3000"
        string restaurant_id FK
        string name
        string veg_type "veg | egg | nonveg"
        bool jain_friendly
        int spice_level "1-5"
        json allergens
        float price
        int prep_minutes
        float rating
    }

    CartItem {
        int id PK
        int user_id FK
        string dish_id FK
        string restaurant_id FK
        int quantity
        float unit_price
        string notes
    }

    Confirmation {
        string id PK "CNF-..."
        int user_id FK
        string action "preview_order | high_value_override"
        json payload
        string summary
        string status "pending | consumed | rejected | expired"
        datetime expires_at
    }

    Order {
        string id PK "ORD-..."
        int user_id FK
        string restaurant_id FK
        string restaurant_name
        string confirmation_id
        json items
        float total_amount
        string delivery_address
        string status "PLACED | ACCEPTED | PREPARING | OUT_FOR_DELIVERY | DELIVERED | CANCELLED"
        int eta_minutes
        string delivery_partner
        json status_history
    }
```

### Order Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> PLACED: place_order(valid confirmation_id)
    PLACED --> ACCEPTED: Simulator tick (+delivery_partner)
    ACCEPTED --> PREPARING: Simulator tick
    PREPARING --> OUT_FOR_DELIVERY: Simulator tick
    OUT_FOR_DELIVERY --> DELIVERED: Simulator tick (eta=0)
    PLACED --> CANCELLED: cancel_order()
    ACCEPTED --> CANCELLED: cancel_order()
    PREPARING --> CANCELLED: cancel_order()
```

---

## 3. Key Trade-offs & Engineering Decisions

| Area | Decision | Rationale & Trade-offs |
| :--- | :--- | :--- |
| **Safety Enforcement** | Hardcoded deterministic guardrails in [guardrails.py](backend/app/guardrails.py) (`is_open`, diet, allergens, `> ₹2,000` gate, injection sanitization) | **Trade-off**: Slight extra validation latency (~1–2 ms) per call, **Gain**: LLM hallucinations or prompt injections in restaurant descriptions (`R007`, etc.) can never force an unsafe item into a cart or place an unconfirmed order. |
| **Two-Phase Checkout** | Mandatory `preview_order` → expiring `CNF-...` token → `place_order(confirmation_id)` | **Trade-off**: Requires an explicit round-trip confirmation before ordering, **Gain**: Guarantees no accidental/autonomous purchases and enforces re-confirmation above `₹2,000`. |
| **MCP Transport & Auth** | Official Python SDK `MCPServer` (v2) with `stateless_http=True` + Bearer JWT `ContextVar` isolation (`current_mcp_user_id`) | **Trade-off**: Stateless HTTP requires passing `Authorization: Bearer <token>` on every `/mcp` request rather than relying on sticky server sessions, **Gain**: Horizontally scalable, works cleanly with `POST /api/eval/token`, Claude, Cursor, and MCP Inspector. `enable_dns_rebinding_protection=False` allows cloud reverse proxies (`onrender.com`) and ASGI test hosts. |
| **LLM Resilience** | Native `google-genai` tool calling with multi-model fallback (`gemini-3.5-flash-lite` → `gemini-3.5-flash` → `gemini-3.1-flash-lite`) + deterministic MCP fallback | **Trade-off**: Deterministic fallback handles structured/common ordering intents rather than open-ended banter, **Gain**: `100%` uptime and `40/40 (100.0%)` eval pass rate even during upstream Gemini `503`/`429` capacity spikes or offline testing. |
| **Database** | SQLite via SQLModel (`DATABASE_URL` configurable for Postgres) | **Trade-off**: Ephemeral container disks reset SQLite state on redeploy (re-seeding the 120 restaurants and 3,000 dishes automatically on boot), **Gain**: Zero external DB dependencies for local dev/evals while remaining a single env-var swap (`DATABASE_URL`) to managed Postgres in production. |
| **Deployment Topology** | Single-container multi-stage [Dockerfile](Dockerfile) serving `frontend/dist`, `/api/*`, and `/mcp` on one origin | **Trade-off**: Rebuilds both frontend and backend together on deploy, **Gain**: Eliminates cross-origin CORS/SSE proxy complexity and deploys as one free-tier Render Web Service. |
