from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from auth import router as auth_router
from database import init_db, try_conn


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # create tables if missing
    yield


app = FastAPI(lifespan=lifespan)
app.add_middleware(
  CORSMiddleware,
  allow_origins=["http://localhost:5173"],
  allow_credentials=True,
  allow_methods=["*"],
  allow_headers=["*"],
)

app.include_router(auth_router)


@app.get("/")
def root():
    # tests if backend can be reached, and also can connect to the db
    return {"message": f"Hello we are Team Hot Honey! {try_conn()}"}
