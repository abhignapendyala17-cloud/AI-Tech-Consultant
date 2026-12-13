from fastapi import FastAPI

from app.config import settings


app = FastAPI(
    title="Knowledge Brain",
    description="Task 1 API for the Brilliant Directories knowledge system.",
    version="0.1.0",
)


@app.get("/health")
def health():
    """Return a simple status so clients can confirm that the API is running."""
    return {"status": "ok"}

