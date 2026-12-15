from datetime import date

from flask import g, request, redirect, jsonify, abort, flash, url_for

from app.controllers.admin_routes import *
from app.login_manager import require_login

from app.controllers.admin_routes import admin
from app.controllers.errors_routes.handlers import *
from app.logic.getPositions import *
from app.logic.positionReview import savePositionDraft, approvePositionRevision, PositionReviewError
from app.models.formHistory import FormHistory
from app.models.positionHistory import PositionHistory
from app.models.user import *
from app.models.term import *
from app.models.department import *
from app.models.allocation import *
from app.models.laborStatusForm import *

from app.logic.manageDepartments import * 



@admin.route('/admin/manageDepartments/', methods=['GET'])
@admin.route('/admin/manageDepartments/<academicYear>', methods=['GET']) 
def manageDepartments(academicYear = None):
    """
    Returns the Manage Departments page, which allows the admin to view all the departments
    and their allocations.  
    """

    # Checking Admin Rights
    currentUser = require_login()
    if not currentUser:                    # If the current user is not logged in
        return render_template('errors/403.html')
    if not currentUser.isLaborAdmin:   
        if currentUser.student:
            return redirect('/laborHistory/' + currentUser.student.ID)
        elif currentUser.supervisor:
            return render_template('errors/403.html'), 403


    # The condition below may be deleted if the routing to the Manage Departments page is changed. 
    if academicYear == None: 
        academicYear = g.openTerm.termCode
    else: 
        academicYear = int(academicYear)


    currentAY, previousAY, nextAY = generateAdjacentYears(academicYear)
    chosenAY = Term.get(Term.termCode == academicYear)

    breakHoursByDepartment = {row["department"]: str(row["totalHours"] or 0) for row in getUsedBreakHours(chosenAY)}

    activeDepartments = getActiveDepartmentsWithAllocation(chosenAY)
    inactiveDepartments = Department.select().where(Department.isActive == False)  
    
    allocationStatus = {
        department.departmentID: getAllocationStatus(chosenAY, department)
        for department in activeDepartments
    }

    allSupervisors= Supervisor.select().order_by(Supervisor.LAST_NAME)

    return render_template( 'admin/manageDepartments.html',
                            activeDepartments = activeDepartments,
                            inactiveDepartments = inactiveDepartments,
                            allSupervisors = allSupervisors,
                            currentAY = currentAY,
                            previousAY = previousAY,
                            nextAY = nextAY,
                            academicYear = chosenAY.termName,
                            breakHoursByDepartment = breakHoursByDepartment,
                            allocationStatus = allocationStatus
                            )



@admin.route('/admin/complianceStatus', methods=['POST'])
def complianceStatusCheck():
    """
    This function changes the compliance status in the database for labor status forms.  
    It works in collaboration with the ajax call in manageDepartments.js
    """
    try:
        rsp = request.get_json()
        if rsp:
            department = Department.get(int(rsp['deptName']))
            department.departmentCompliance = not department.departmentCompliance
            department.save()
            return jsonify({"Success": True})
    except Exception as e:
        print(e)
        return jsonify({"Success": False})



@admin.route('/admin/manageDepartments/<org>/<account>/allocationReview', methods=['GET'])
def allocationReview(org=None, account=None):
    """
    Returns the Allocation Review page/form, which can only be accessed through
    the Manage Departments page.  
    """

    # Retrieving the departments based on the org and account numbers 
    try:
        dept = Department.get(Department.ORG == org, Department.ACCOUNT == account)
    except (NameError, DoesNotExist):
        abort(404)
    
    # Checking admin rights
    currentUser = require_login()
    if not currentUser:                    # If the current user is not logged in
        return render_template('errors/403.html')
    if not currentUser.isLaborAdmin: 
        if currentUser.student:
            return redirect('/laborHistory/' + currentUser.student.ID)
        elif currentUser.supervisor:
            return render_template('errors/403.html'), 403

    # Retrieving the next year 
    # DON'T DELETE THE UNDERSCORES
    _, _, nextAY = generateAdjacentYears()
    # The generateAdjacentYears() function returns a tuple of three elements, and we only need the third value

    return render_template('admin/allocationReview.html', department = dept, nextAY = nextAY)


def _getLaborAdmin():
    """
    Returns the logged-in user if they are a labor admin, otherwise None.
    Used by the position review routes, which are admin only.
    """
    currentUser = require_login()
    if currentUser and currentUser.isLaborAdmin:
        return currentUser
    return None


@admin.route('/admin/manageDepartments/<org>/<account>/positionreview', methods=['GET'])
def positionreview(org=None, account=None):
    if not _getLaborAdmin():
        return render_template('errors/403.html'), 403

    try:
        dept = Department.get(Department.ORG == org, Department.ACCOUNT == account)
    except (NameError, DoesNotExist):
        abort(404)

    positionsList = getToBeReviewedPosition(dept)

    return render_template('admin/positionreview.html',
                            positions = positionsList,
                            department = dept

    )

@admin.route('/admin/manageDepartments/<org>/<account>/positionreview/<poscode>', methods=['GET'])
def individualpositions(org=None, account=None,poscode=None):
    if not _getLaborAdmin():
        return render_template('errors/403.html'), 403

    try:
        dept = Department.get(Department.ORG == org, Department.ACCOUNT == account)
    except (NameError, DoesNotExist):
        abort(404)

    previous_pos = getPosition(dept,poscode,status='Active')
    new_requested_position = getRequestedPosition(dept,poscode)

    if not previous_pos or not new_requested_position:
        abort(404)


    Previous_position_desc = getPositionDescriptionSections(previous_pos)
    new_position_desc = getPositionDescriptionSections(new_requested_position)
    


    return render_template('admin/individualPositionReview.html',
                            department = dept,
                            prePosition= previous_pos,
                            prevPosSections = Previous_position_desc,
                            newRequestedPos = new_requested_position,
                            newPosSections = new_position_desc

    )


def _loadPositionReview(org, account, poscode):
    """
    Shared setup for the save and approve routes. Returns
    (dept, position, sections, None) on success, or
    (None, None, None, (json response, status code)) on failure.
    """
    try:
        dept = Department.get(Department.ORG == org, Department.ACCOUNT == account)
    except DoesNotExist:
        return None, None, None, (jsonify({"success": False, "message": "Department not found."}), 404)

    position = getRequestedPosition(dept, poscode)
    if not position:
        return None, None, None, (jsonify({"success": False, "message": f"No revision of {poscode} is waiting for review."}), 404)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, None, None, (jsonify({"success": False, "message": "Request body must be a JSON object."}), 400)
    sections = data.get("sections", [])
    if not isinstance(sections, list):
        return None, None, None, (jsonify({"success": False, "message": "sections must be a list."}), 400)

    return dept, position, sections, None


@admin.route('/admin/manageDepartments/<org>/<account>/positionreview/<poscode>/save', methods=['POST'])
def savePositionReview(org=None, account=None, poscode=None):
    """
    Saves the admin's edits to a requested position without approving it.
    The position becomes Drafted and stays in the review list.
    """
    if not _getLaborAdmin():
        return jsonify({"success": False, "message": "Only labor admins can review positions."}), 403

    dept, position, sections, error = _loadPositionReview(org, account, poscode)
    if error:
        return error

    try:
        savePositionDraft(position, sections)
    except PositionReviewError as e:
        return jsonify({"success": False, "message": str(e)}), 400

    return jsonify({"success": True, "message": f"Draft of {position.positionTitle} saved."})


@admin.route('/admin/manageDepartments/<org>/<account>/positionreview/<poscode>/approve', methods=['POST'])
def approvePositionReview(org=None, account=None, poscode=None):
    """
    Approves a requested position: the edits are saved, the old Active version
    becomes Inactive and this revision becomes Active.
    """
    currentUser = _getLaborAdmin()
    if not currentUser:
        return jsonify({"success": False, "message": "Only labor admins can review positions."}), 403

    dept, position, sections, error = _loadPositionReview(org, account, poscode)
    if error:
        return error

    try:
        approvePositionRevision(dept, position, sections, currentUser)
    except PositionReviewError as e:
        return jsonify({"success": False, "message": str(e)}), 400

    flash(f"{position.positionTitle} ({position.positionCode}) has been approved.", "success")
    return jsonify({"success": True,
                    "redirect": url_for('admin.positionreview', org=org, account=account)})