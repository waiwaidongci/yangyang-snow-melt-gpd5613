from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from src.cache import write_allowed
from src.domain.contract import RESOURCE
from src.enums import Role
from src.errors import Problem
from src.security import current_user, require
from src.schemas.datasets import DatasetDetail, DatasetInput, DatasetItem, SupplementInput, SupplementResult
from src.services import datasets


router = APIRouter(prefix=f"/{RESOURCE}", tags=["Observation batches"])


@router.get("", response_model=list[DatasetItem])
def list_batches(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return datasets.list_batches(limit, offset)


@router.post("", response_model=DatasetItem, status_code=201)
def ingest(data: DatasetInput, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"ingest:{user['id']}", 12):
        raise Problem(429, "ingest_limited", "Ingestion quota reached.")
    return datasets.ingest(data, user["id"])


@router.get("/{dataset_id}", response_model=DatasetDetail)
def inspect(dataset_id: UUID, _user=Depends(current_user)):
    return datasets.detail(dataset_id)


@router.post("/{dataset_id}/supplements", response_model=SupplementResult)
def supplement(dataset_id: UUID, data: SupplementInput, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"supplement:{user['id']}", 12):
        raise Problem(429, "supplement_limited", "Supplement quota reached.")
    return datasets.supplement(dataset_id, data, user["id"])


@router.get("/{dataset_id}/remeasurement-windows")
def remeasurement_windows(
    dataset_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return datasets.remeasurement_windows(dataset_id, limit, offset)
