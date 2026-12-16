from sqlalchemy import select, func
from app.models.activePosition import *
from app.models.laborStatusForm import *
from app.models.department import * 
from app.models import mainDB
from app.models.Tracy.stuposn import STUPOSN
from app.logic.departmentPositions import updatePositionRecords

def update_active_positions():
    with app.app_context():
        with mainDB.transaction():
            activePositions = list(
                STUPOSN.query
                    .with_entities( STUPOSN.DEPT_NAME, STUPOSN.POSN_CODE, func.min(STUPOSN.POSN_TITLE).label("POSN_TITLE"), func.min(STUPOSN.WLS).label("WLS"))
                    .group_by(STUPOSN.DEPT_NAME, STUPOSN.POSN_CODE).order_by(STUPOSN.DEPT_NAME).all())
            existingPositions = {position.POSN_CODE: position for position in ActivePosition.select()}
            incomingPositions = {position[1]: position for position in activePositions}

            newPositions = incomingPositions.keys() - existingPositions.keys()
            inactivePositions = existingPositions.keys() - incomingPositions.keys()
            unchangedPositions = incomingPositions.keys() & existingPositions.keys()

            for key in newPositions:
                position = incomingPositions[key]
                department = Department.get_or_none(Department.DEPT_NAME == position[0])
                ActivePosition.create(department=department, POSN_TITLE=position[2], POSN_CODE=position[1], WLS=position[3])

            print(f"New positions: {len(newPositions)}")
            print(f"Now inactive positions: {len(inactivePositions)}")
            print(f"Already active positions: {len(unchangedPositions)}")
    
def update_active_departments():
    with app.app_context():
        with mainDB.transaction():
            departmentsPulledFromTracy, departmentsUpdated, departmentsNotFound, departmentsFailed = updatePositionRecords()
            print(f"Departments pulled from tracy: {departmentsPulledFromTracy}")
            print(f"Departments updated: {departmentsUpdated}")
            print(f"Departments not found: {departmentsNotFound}")
            print(f"Departments Failed: {departmentsFailed}")
            print("====================================")


if __name__ == "__main__":
    update_active_departments()
    update_active_positions()
