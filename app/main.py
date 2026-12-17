from pathlib import Path
from fastapi import Request
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID
from typing import List
from math import isfinite
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_active_user
from app.models.calculation import Calculation
from app.models.user import User
from app.schemas.calculation import CalculationBase, CalculationCreate, CalculationRead, CalculationUpdate
from app.schemas.token import TokenResponse
from app.schemas.user import UserCreate, UserResponse, UserLogin
from app.database import Base, get_db, engine

# Create tables on startup
@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Creating tables...")
    Base.metadata.create_all(bind=engine)
    print("Tables created successfully!")
    yield

app = FastAPI(
    title="Orbit Calculator API",
    description="API for managing calculations",
    version="1.0.0",
    lifespan=lifespan
)

# ------------------------------------------------------------------------------
# Health Endpoint
# ------------------------------------------------------------------------------
@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Omit raw input to avoid echoing passwords in validation errors.
    return JSONResponse(status_code=422, content={"detail": [
        {key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()
    ]})


ROOT = Path(__file__).resolve().parents[1]
templates = Jinja2Templates(directory=ROOT / "templates")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/", include_in_schema=False)
def home(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@app.get("/login", include_in_schema=False)
@app.get("/login.html", include_in_schema=False)
def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html")


@app.get("/register", include_in_schema=False)
@app.get("/register.html", include_in_schema=False)
def registration_page(request: Request):
    return templates.TemplateResponse(request=request, name="register.html")


@app.get("/dashboard/view/{calc_id}", include_in_schema=False)
def view_page(request: Request, calc_id: UUID):
    return templates.TemplateResponse(request=request, name="view_calculation.html",
                                      context={"calc_id": calc_id})


@app.get("/dashboard/edit/{calc_id}", include_in_schema=False)
def edit_page(request: Request, calc_id: UUID):
    return templates.TemplateResponse(request=request, name="edit_calculation.html",
                                      context={"calc_id": calc_id})


@app.get("/dashboard", include_in_schema=False)
def dashboard(request: Request):
    return templates.TemplateResponse(request=request, name="dashboard.html")


class EmailLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


@app.post("/login", response_model=TokenResponse, tags=["users"])
def login_email(credentials: EmailLogin, db: Session = Depends(get_db)):
    return authenticate(credentials.email, credentials.password, db)


@app.get("/health", tags=["health"])
def read_health():
    return {"status": "ok"}

# ------------------------------------------------------------------------------
# User Registration Endpoint
# ------------------------------------------------------------------------------
@app.post("/register", response_model=UserResponse, status_code=201, tags=["users"])
@app.post("/users/register", response_model=UserResponse, status_code=201, tags=["users"])
@app.post(
    "/auth/register", include_in_schema=False,
    response_model=UserResponse, 
    status_code=status.HTTP_201_CREATED,
    tags=["auth"]
)
def register(user_create: UserCreate, db: Session = Depends(get_db)):
    # Exclude confirm_password before passing data to User.register
    user_data = user_create.model_dump(exclude={"confirm_password"})
    try:
        user = User.register(db, user_data)
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username or email already exists")
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

# ------------------------------------------------------------------------------
# User Login Endpoints
# ------------------------------------------------------------------------------
@app.post("/users/login", response_model=TokenResponse, tags=["users"])
@app.post("/auth/login", include_in_schema=False, response_model=TokenResponse, tags=["auth"])
def login_json(user_login: UserLogin, db: Session = Depends(get_db)):
    """Login with JSON payload"""
    return authenticate(user_login.username, user_login.password, db)


def authenticate(identifier: str, password: str, db: Session):
    auth_result = User.authenticate(db, identifier, password)
    if auth_result is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = auth_result["user"]
    db.commit()  # Commit the last_login update

    expires_at = auth_result["expires_at"]
    return TokenResponse(
        access_token=auth_result["access_token"],
        refresh_token=auth_result["refresh_token"],
        token_type="bearer",
        expires_at=expires_at,
        user_id=user.id,
        username=user.username,
        email=user.email,
        first_name=user.first_name,
        last_name=user.last_name,
        is_active=user.is_active,
        is_verified=user.is_verified
    )

@app.post("/auth/token", tags=["auth"])
def login_form(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """Login with form data for Swagger UI"""
    auth_result = User.authenticate(db, form_data.username, form_data.password)
    if auth_result is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    db.commit()
    return {
        "access_token": auth_result["access_token"],
        "token_type": "bearer"
    }

# ------------------------------------------------------------------------------
# Calculations Endpoints (BREAD)
# ------------------------------------------------------------------------------
# Create (Add) Calculation – using CalculationBase so that 'user_id' from the client is ignored.
@app.post(
    "/calculations",
    response_model=CalculationRead,
    status_code=status.HTTP_201_CREATED,
    tags=["calculations"],
)
def create_calculation(
    calculation_data: CalculationBase,
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Compute and persist a calculation.
    
    The endpoint reads the calculation type and inputs from the request (ignoring any extra fields),
    computes the result using the appropriate operation, and assigns the authenticated user's ID.
    """
    try:
        # Only the signed-in user may own the record.
        data = CalculationCreate(user_id=current_user.id, **calculation_data.model_dump())
        new_calculation = Calculation.create(
            calculation_type=data.type,
            user_id=data.user_id,
            inputs=data.inputs,
        )
        new_calculation.result = new_calculation.get_result()
        if not isfinite(new_calculation.result):
            raise ValueError("Result out of range")

        # Persist the calculation to the database.
        db.add(new_calculation)
        db.commit()
        db.refresh(new_calculation)
        return new_calculation

    except (ValueError, OverflowError) as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

# Browse / List Calculations (for the current user)
@app.get("/calculations", response_model=List[CalculationRead], tags=["calculations"])
def list_calculations(
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    calculations = db.query(Calculation).filter(Calculation.user_id == current_user.id).order_by(Calculation.created_at.desc()).all()
    return calculations

# Read / Retrieve a Specific Calculation by ID
@app.get("/calculations/{calc_id}", response_model=CalculationRead, tags=["calculations"])
def get_calculation(
    calc_id: str,
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    try:
        calc_uuid = UUID(calc_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid calculation id format.")
    calculation = db.query(Calculation).filter(
        Calculation.id == calc_uuid,
        Calculation.user_id == current_user.id
    ).first()
    if not calculation:
        raise HTTPException(status_code=404, detail="Calculation not found.")
    return calculation

# Edit / Update a Calculation
@app.put("/calculations/{calc_id}", response_model=CalculationRead, tags=["calculations"])
def update_calculation(
    calc_id: str,
    calculation_update: CalculationUpdate,
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    try:
        calc_uuid = UUID(calc_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid calculation id format.")
    calculation = db.query(Calculation).filter(
        Calculation.id == calc_uuid,
        Calculation.user_id == current_user.id
    ).first()
    if not calculation:
        raise HTTPException(status_code=404, detail="Calculation not found.")

    if not calculation_update.inputs:
        raise HTTPException(status_code=422, detail="Provide inputs to update")
    try:
        candidate = Calculation.create(calculation_update.type or calculation.type,
                                       current_user.id, calculation_update.inputs)
        result = candidate.get_result()
        if not isfinite(result):
            raise ValueError("Result out of range")
    except (ValueError, OverflowError) as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Updating a discriminator on a live ORM instance leaves its Python class stale.
    # Write the row atomically, then reload it through the polymorphic mapper.
    db.expunge(calculation)
    table = Calculation.__table__
    db.execute(update(table).where(table.c.id == calc_uuid, table.c.user_id == current_user.id)
               .values(type=candidate.type, inputs=candidate.inputs, result=result,
                       updated_at=datetime.utcnow()))
    db.commit()
    return get_calculation(calc_id, current_user, db)


# Delete a Calculation
@app.delete("/calculations/{calc_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["calculations"])
def delete_calculation(
    calc_id: str,
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    try:
        calc_uuid = UUID(calc_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid calculation id format.")
    calculation = db.query(Calculation).filter(
        Calculation.id == calc_uuid,
        Calculation.user_id == current_user.id
    ).first()
    if not calculation:
        raise HTTPException(status_code=404, detail="Calculation not found.")
    db.delete(calculation)
    db.commit()
    return None

# ------------------------------------------------------------------------------
# Main Block to Run the Server
# ------------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8001, log_level="info")
