"""Model contracts and validation of untrusted or subsequently edited inputs."""
import pytest
from pydantic import ValidationError

from app.models.calculation import Calculation
from app.models.user import User
from app.schemas.calculation import CalculationBase, CalculationUpdate
from app.schemas.user import PasswordUpdate, UserCreate


def signup(password):
    return UserCreate(first_name="Test", last_name="Student", username="tester",
                      email="tester@example.com", password=password, confirm_password=password)


@pytest.mark.parametrize("password,reason", [
    ("short", "at least 8"), ("lowercase1!", "uppercase"), ("UPPERCASE1!", "lowercase"),
    ("MissingDigits!", "digit"), ("MissingSymbol1", "special character"),
])
def test_registration_policy(password, reason):
    with pytest.raises(ValidationError, match=reason):
        signup(password)


def test_revalidate_edited_password():
    user = signup("ValidDemo1!")
    user.password = user.confirm_password = "Aa1!"
    with pytest.raises(ValidationError, match="at least 8"):
        UserCreate.model_validate(user)


def test_password_change():
    data = dict(current_password="Initial1!", new_password="Changed2!", confirm_new_password="Changed2!")
    assert PasswordUpdate(**data).new_password == "Changed2!"
    with pytest.raises(ValidationError, match="do not match"):
        PasswordUpdate(**{**data, "confirm_new_password": "Different3!"})
    with pytest.raises(ValidationError, match="different"):
        PasswordUpdate(**{**data, "current_password": "Changed2!"})


@pytest.mark.parametrize("schema,extra", [(CalculationBase, {"type": "addition"}), (CalculationUpdate, {})])
def test_revalidate_shortened_list(schema, extra):
    data = schema(inputs=[1, 2], **extra)
    data.inputs.pop()
    with pytest.raises(ValidationError, match="At least two"):
        schema.model_validate(data)


@pytest.mark.parametrize("operation", ["addition", "subtraction", "multiplication", "division"])
@pytest.mark.parametrize("invalid", [None, [1]])
def test_operation_guards(operation, invalid):
    calc = Calculation.create(operation, user_id=None, inputs=[1, 2])
    calc.inputs = invalid
    with pytest.raises(ValueError, match="Inputs must be a list"):
        calc.get_result()


def test_base_requires_concrete_operation():
    calc = Calculation(inputs=[3, 4])
    assert "inputs=[3, 4]" in repr(calc)
    with pytest.raises(NotImplementedError):
        calc.get_result()


def test_update_profile_preserves_password_hash():
    hashed = User.hash_password("Initial1!")
    user = User(hashed_password=hashed, first_name="Before")
    assert user.update(first_name="After") is user
    assert user.first_name == "After" and user.updated_at is not None
    assert user.hashed_password == hashed and user.verify_password("Initial1!")
