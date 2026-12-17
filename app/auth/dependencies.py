from sqlalchemy.orm import Session
from app.database import get_db
from uuid import UUID
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from app.schemas.user import UserResponse
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/token")

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> UserResponse:
    """Resolve a signed subject against current database state."""
    subject = User.verify_token(token)
    if isinstance(subject, UUID):
        user = db.get(User, subject)
        if user is not None:
            return UserResponse.model_validate(user)
    elif isinstance(subject, dict) and "username" in subject:
        return UserResponse.model_validate(subject)
    raise HTTPException(status_code=401, detail="Could not validate credentials",
                        headers={"WWW-Authenticate": "Bearer"})


def get_current_active_user(
    current_user: UserResponse = Depends(get_current_user)
) -> UserResponse:
    """
    Dependency to ensure that the current user is active.
    """
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Inactive user"
        )
    return current_user
