from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from fixhub.controllers import report
from fixhub.database import get_db
from fixhub.routers.auth import require_staff

router = APIRouter(prefix="/reports", tags=["reports"], dependencies=[Depends(require_staff)])


@router.get("/summary")
def summary(db: Session = Depends(get_db)):
    return report.summary(db)
