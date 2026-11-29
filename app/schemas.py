from datetime import UTC, date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models import Priority, Status

ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
TaskTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Description = Annotated[str, Field(max_length=5000)]
ProjectId = Annotated[int, Field(gt=0, le=2147483647)]


def utc_today() -> date:
    return datetime.now(UTC).date()


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Patch(Input):
    @model_validator(mode="after")
    def check_nulls(self):
        for field in self.model_fields_set - {"description", "due_date"}:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ProjectCreate(Input):
    name: ProjectName
    description: Description | None = None


class ProjectPatch(Patch):
    name: ProjectName | None = None
    description: Description | None = None


class ProjectRead(ProjectCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime


class TaskCreate(Input):
    project_id: ProjectId
    title: TaskTitle
    description: Description | None = None
    status: Status = Status.TODO
    priority: Priority = Priority.MEDIUM
    due_date: date | None = Field(default=None, description="Inclusive deadline in UTC.")


class TaskPatch(Patch):
    project_id: ProjectId | None = None
    title: TaskTitle | None = None
    description: Description | None = None
    status: Status | None = None
    priority: Priority | None = None
    due_date: date | None = None


class TaskRead(TaskCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    overdue: bool


class ProjectStats(BaseModel):
    project_id: int
    total: int
    todo: int
    in_progress: int
    done: int
    overdue: int
    completion_percent: float


class Holiday(BaseModel):
    date: date
    name: str
    country_code: str = Field(alias="countryCode")
    national_holiday: bool = Field(alias="nationalHoliday")
    subdivision_codes: list[str] | None = Field(default=None, alias="subdivisionCodes")
    holiday_types: list[str] = Field(alias="holidayTypes")
