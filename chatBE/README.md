# Chat System Backend (chatBE)

FastAPI backend for a 1:1 real-time chat application. It provides user registration, JWT authentication with logout (token revocation), message history over REST, and live messaging over WebSockets. Data is stored via SQLAlchemy (SQLite by default, PostgreSQL supported).

## Tech stack

| Concern | Library |
| --- | --- |
| Web framework | FastAPI + Uvicorn |
| ORM / DB | SQLAlchemy 2.0 (SQLite default, PostgreSQL via `psycopg2-binary`) |
| Validation | Pydantic v2, `email-validator` |
| Password hashing | passlib (bcrypt) |
| Auth tokens | PyJWT (HS256) |
| Config | python-dotenv |
| Python | 3.12.7 (see `runtime.txt`) |

## Project structure

```
chatBE/
├── app/
│   ├── main.py          # FastAPI app, CORS, router registration, startup hook
│   ├── config.py        # Environment-based settings
│   ├── database.py      # Engine, SessionLocal, create_tables()
│   ├── models.py        # SQLAlchemy models: User, Message, RevokedToken
│   ├── schemas.py       # Pydantic request/response schemas
│   ├── auth.py          # get_current_user dependency (JWT validation)
│   └── api/
│       ├── users.py     # Signup, login, logout, current user, list users
│       ├── messages.py  # Send message, fetch conversation (REST)
│       └── websocket.py # Real-time chat endpoint
├── scripts/
│   └── delete_user.py   # CLI helper to delete a user and their messages
├── .env.example
├── environment.yml      # Conda environment
├── requirements.txt
└── runtime.txt
```

## Setup and running

```powershell
cd chatBE

# Option A: conda
conda env create -f environment.yml
conda activate chatsystem

# Option B: venv
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# configure environment
copy .env.example .env      # then edit JWT_SECRET

# run (from the chatBE folder)
uvicorn app.main:app --reload
```

- API: http://127.0.0.1:8000
- Interactive docs (Swagger): http://127.0.0.1:8000/docs
- Health check: `GET /` returns `{"message": "Chat System API is running"}`

Note: `requirements.txt` is UTF-16 encoded. If `pip install -r` fails on your platform, re-save it as UTF-8.

## Configuration

Loaded from `.env` in [app/config.py](app/config.py).

| Variable | Default | Description |
| --- | --- | --- |
| `APP_NAME` | `Chat System API` | Application name |
| `DATABASE_URL` | `sqlite:///./chat.db` | SQLAlchemy URL (e.g. `postgresql://user:pass@host/db`) |
| `JWT_SECRET` | `change-this-secret` | Secret used to sign tokens. Always override in production |
| `JWT_ALGORITHM` | `HS256` | JWT signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Token lifetime |

## End-to-end flow

### 1. Startup

1. `uvicorn app.main:app` imports [app/main.py](app/main.py), which creates the `FastAPI` app.
2. CORS middleware is added. Allowed origins are the `ALLOWED_ORIGINS` list in `main.py` (`http://localhost:5173` and `https://chatsystem-fe.vercel.app`), with credentials, all methods and all headers allowed. A browser origin not in the list gets `400 Bad Request` on the `OPTIONS` preflight.
3. The `users`, `messages` and `websocket` routers are registered.
4. On the `startup` event, `create_tables()` runs `Base.metadata.create_all()`, creating `users`, `messages` and `revoked_tokens` if they do not exist. There are no migrations applied automatically (Alembic is installed but not configured).

### 2. Database layer

[app/database.py](app/database.py) builds the engine from `DATABASE_URL`. For SQLite it sets `check_same_thread=False` so sessions can be used across FastAPI's worker threads. `SessionLocal` is a session factory (`autoflush=False`, `autocommit=False`). Each endpoint opens its own session and closes it in a `finally` block.

### 3. Data model

| Table | Columns |
| --- | --- |
| `users` | `id`, `username` (unique, 3-50), `email` (unique), `hashed_password`, `created_at` |
| `messages` | `id`, `sender_id` -> users.id, `receiver_id` -> users.id, `content` (max 2000), `created_at` |
| `revoked_tokens` | `id`, `jti` (unique), `expires_at` |

### 4. Registration

`POST /users/`

1. Body validated by `UserCreate`: `username` 3-50 chars, valid `email`, `password` min 6 chars.
2. Checks for an existing user with the same username or email; returns `400` if found.
3. Password is hashed with bcrypt (passlib) and the user is stored. A DB `IntegrityError` (race condition) is also mapped to `400`.
4. Returns `201` with `UserRead` (`id`, `username`, `email`). The password hash is never returned.

### 5. Login

`POST /users/login` with `{"username": "...", "password": "..."}`

1. Looks up the user and verifies the bcrypt hash. Failure returns `401` with a generic message.
2. Creates a JWT with claims `sub` (user id), `username`, `exp` (now + `ACCESS_TOKEN_EXPIRE_MINUTES`) and `jti` (random UUID).
3. Returns `{"access_token": "<jwt>", "token_type": "bearer"}`.

The client sends this token on protected requests as `Authorization: Bearer <token>`.

### 6. Authentication of protected routes

[app/auth.py](app/auth.py) `get_current_user` is a FastAPI dependency:

1. Extracts the bearer token via `HTTPBearer`.
2. Decodes and verifies signature and expiry. Missing `sub`/`jti` or any JWT error returns `401`.
3. Checks `revoked_tokens` for the `jti`; if present returns `401 Token has been logged out`.
4. Loads the user by `sub`; returns `401` if the user no longer exists.
5. Returns the `User` to the endpoint.

### 7. Logout

`POST /users/logout` (requires token)

Because JWTs are stateless, logout stores the token's `jti` and `exp` in `revoked_tokens`. From then on `get_current_user` rejects that token even though it has not expired. Calling logout twice is idempotent. Expired rows are not purged automatically.

### 8. Users

- `GET /users/me` (auth): current user profile.
- `GET /users/` : list of all users (`id`, `username`, `email`). Currently unauthenticated; the frontend uses it to build the contact list.

### 9. Messaging over REST

- `POST /messages/` (auth): body `{"receiver_id": int, "content": str(1-2000)}`. Verifies the receiver exists (`404` otherwise), stores the message with `sender_id` from the token, returns `201` `MessageRead`.
- `GET /messages/{other_user_id}` (auth): returns all messages between the current user and `other_user_id` (both directions), ordered by `created_at` ascending. This is used to load chat history.

### 10. Real-time messaging over WebSocket

Endpoint: `ws://<host>/ws/chat/{user_id}`

1. The client connects and the server accepts and registers the socket in the in-memory `active_connections[user_id]` dict.
2. The client sends JSON text frames: `{"receiver_id": 2, "content": "hello"}`.
3. The server validates the frame. Invalid JSON or missing fields produce `{"error": "..."}` back to the sender and the connection stays open.
4. The message is persisted to the `messages` table.
5. The server builds `{"message_id", "sender_id", "receiver_id", "content"}` and sends it to the receiver (if connected) and echoes it back to the sender.
6. On disconnect the socket is removed from `active_connections`. Offline receivers get the message from history via `GET /messages/{other_user_id}`.

Limitations to be aware of:

- The WebSocket endpoint does not verify a JWT. The `user_id` in the URL is trusted, so any client can impersonate any user. Add token validation (for example a `?token=` query parameter checked with the same logic as `get_current_user`) before production use.
- `active_connections` is per process memory and holds one socket per user. A second connection from the same user replaces the first, and running multiple workers or instances will not share connections (use Redis pub/sub or similar to scale out).
- `receiver_id` is not checked for existence in the WebSocket path.

### Typical client sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant API as FastAPI
    participant DB as Database
    C->>API: POST /users/ (signup)
    API->>DB: insert user (bcrypt hash)
    C->>API: POST /users/login
    API-->>C: JWT (sub, jti, exp)
    C->>API: GET /users/ , GET /messages/{id} (Bearer JWT)
    API->>DB: validate jti not revoked, query data
    API-->>C: contacts + history
    C->>API: WS /ws/chat/{my_id}
    C->>API: {"receiver_id", "content"}
    API->>DB: insert message
    API-->>C: echo to sender
    API-->>C: push to receiver (if online)
    C->>API: POST /users/logout
    API->>DB: insert jti into revoked_tokens
```

## API summary

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| GET | `/` | No | Health check |
| POST | `/users/` | No | Register |
| POST | `/users/login` | No | Login, returns JWT |
| GET | `/users/me` | Yes | Current user |
| POST | `/users/logout` | Yes | Revoke current token |
| GET | `/users/` | No | List users |
| POST | `/messages/` | Yes | Send message |
| GET | `/messages/{other_user_id}` | Yes | Conversation history |
| WS | `/ws/chat/{user_id}` | No | Real-time chat |

## Utility script

Delete a user and all messages they sent or received:

```powershell
python scripts/delete_user.py <username>
```

Messages are removed first because of the foreign keys, then the user. Run it from `chatBE` so `app` is importable and the same `DATABASE_URL` is used.

## Deployment notes

- Set a strong `JWT_SECRET` and a production `DATABASE_URL` (PostgreSQL recommended; the SQLite file is local only).
- Add the deployed frontend origin to `ALLOWED_ORIGINS` in [app/main.py](app/main.py).
- Run with `uvicorn app.main:app --host 0.0.0.0 --port $PORT` (single worker unless the WebSocket connection registry is externalized).
