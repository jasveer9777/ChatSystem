from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import create_tables
from app.api.messages import router as message_router
from app.api.users import router as user_router
from app.api.websocket import router as websocket_router


# must match the browser Origin exactly (scheme + host, no trailing slash)
ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "https://chatsystem-fe.vercel.app",
]

# Vercel preview/branch URLs change per deployment but share the account suffix
ALLOWED_ORIGIN_REGEX = r"https://[a-z0-9-]+-jp-b615\.vercel\.app"

app = FastAPI(
    title="Chat System API",
    description="Backend API for a real-time chat application.",
    version="0.1.0",
)

# allows the Vite dev server (different origin/port) to call this API from the browser
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=ALLOWED_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(user_router)
app.include_router(message_router)
app.include_router(websocket_router)


@app.on_event("startup")
def startup() -> None:
    create_tables()


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "Chat System API is running"}
