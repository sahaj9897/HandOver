
from sqlalchemy import text
from app.db.database import engine
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import projects
from app.api.routes import tasks
from app.api.routes import reviews
from app.api.routes import agent_runs
from app.api.routes import messages
from app.api.routes import events
from app.api.routes import github
from app.api.routes import auth





app = FastAPI(title="AI Software Engineering Platform")

# Allow requests from React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

# Register API routes
app.include_router(projects.router, prefix="/api")
app.include_router(tasks.router, prefix="/api")
app.include_router(agent_runs.router, prefix="/api")
app.include_router(messages.router, prefix="/api")
app.include_router(events.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(github.router, prefix="/api")


app.include_router(reviews.router, prefix="/api")


@app.on_event("startup")
def recover_interrupted_runs():
    """A restart ends running tasks. Do not leave them as "running"."""
    from app.services.agent_runner import recover_runs
    recover_runs()


@app.get("/")
def home():
    return {"message": "Backend is running"}


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "backend"
    }


@app.get("/db-check")
def database_check():
    try:
        with engine.connect() as connection:
            result = connection.execute(text("SELECT 1"))
            value = result.scalar()

        return {
            "status": "connected",
            "database": "Neon PostgreSQL",
            "test_query": value
        }

    except Exception as e:
        return {
            "status": "failed",
            "error": str(e)
        }
