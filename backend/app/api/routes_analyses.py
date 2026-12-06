from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.comparison import RunId
from app.schemas.intelligence import AnalysisSnapshot
from app.storage.models import AnalysisRecord

router = APIRouter(prefix="/analyses", tags=["analyses"])


def persist_analysis(db: Session, result: AnalysisSnapshot) -> AnalysisSnapshot:
    db.add(AnalysisRecord(id=result.id, subject_id=result.registry.subject_id,
                          context=result.registry.context, snapshot_json=result.model_dump_json()))
    db.commit()
    return result


@router.get("/{analysis_id}", response_model=AnalysisSnapshot)
def get_analysis(analysis_id: RunId, db: Session = Depends(get_db)) -> AnalysisSnapshot:
    record = db.get(AnalysisRecord, analysis_id)
    if record is None:
        raise HTTPException(404, detail={"code": "ANALYSIS_NOT_FOUND"})
    return AnalysisSnapshot.model_validate_json(record.snapshot_json)
