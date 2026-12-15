import pytest
from datetime import date
from types import SimpleNamespace

from app.models import mainDB
from app.models.department import Department
from app.models.positionHistory import PositionHistory
from app.models.positionDescriptionSection import PositionDescriptionSection
from app.logic.getPositions import getToBeReviewedPosition, getRequestedPosition
from app.logic.positionReview import (updateSectionContents, savePositionDraft,
                                      approvePositionRevision, PositionReviewError)


# approvePositionRevision only reads approver.fullName
ADMIN = SimpleNamespace(fullName="Test Admin")


def createDepartment(departmentID, org):
    return Department.create(departmentID=departmentID, DEPT_NAME=f"Test Dept {departmentID}",
                             ACCOUNT="9999", ORG=org, departmentCompliance=True, isActive=True)


def createPosition(dept, code, status, revisionDate, title="Test Position", wls=2):
    return PositionHistory.create(positionTitle=title, positionCode=code, department=dept,
                                  status=status, wls=wls, revisionDate=revisionDate,
                                  revisedBy="Department Supervisor")


def createSections(position, contents):
    return [PositionDescriptionSection.create(position=position, sectionTitle=f"<h4>Section {i}</h4>",
                                              sectionContent=content, order=i)
            for i, content in enumerate(contents, start=1)]


def createRevision(dept, code="S90001"):
    """
    An Active position with a Requested revision of it, each with two sections.
    Returns (active, requested, requestedSections).
    """
    active = createPosition(dept, code, "Active", "2024-01-01")
    createSections(active, ["<p>Old duties</p>", "<p>Old learning</p>"])
    requested = createPosition(dept, code, "Requested", "2025-06-01", wls=3)
    requestedSections = createSections(requested, ["<p>New duties</p>", "<p>New learning</p>"])
    return active, requested, requestedSections


def reload(model):
    return type(model).get_by_id(model.id)


@pytest.mark.integration
def test_getToBeReviewedPosition():
    """
    The review list has Requested and Drafted revisions of positions that are Active
    in the same department, newest first, and nothing else.
    """
    with mainDB.atomic() as transaction:
        dept = createDepartment(9001, "9001")
        otherDept = createDepartment(9002, "9002")

        # Requested revision of an active position: listed
        createPosition(dept, "S90001", "Active", "2024-01-01")
        requested = createPosition(dept, "S90001", "Requested", "2025-01-01")

        # Drafted revision of an active position: listed, and newer so it comes first
        createPosition(dept, "S90002", "Active", "2024-01-01")
        drafted = createPosition(dept, "S90002", "Drafted", "2025-06-01")

        # Brand-new request with no active version: not a revision, not listed
        createPosition(dept, "S90003", "Requested", "2025-01-01")

        # Active with no revision: not listed
        createPosition(dept, "S90004", "Active", "2024-01-01")

        # Only Inactive history plus a request: not listed
        createPosition(dept, "S90005", "Inactive", "2023-01-01")
        createPosition(dept, "S90005", "Requested", "2025-01-01")

        # Request in this department, but the active version is in another one: not listed
        createPosition(otherDept, "S90006", "Active", "2024-01-01")
        createPosition(dept, "S90006", "Requested", "2025-01-01")

        reviewList = list(getToBeReviewedPosition(dept))

        assert [p.id for p in reviewList] == [drafted.id, requested.id]
        assert list(getToBeReviewedPosition(otherDept)) == []

        # getRequestedPosition finds a single row by code, Drafted included
        assert getRequestedPosition(dept, "S90002").id == drafted.id
        assert getRequestedPosition(dept, "S90003") is None

        transaction.rollback()


@pytest.mark.integration
def test_savePositionDraft():
    """
    Save writes the edited sections and marks the revision Drafted, which keeps it
    in the review list. The active version is not touched.
    """
    with mainDB.atomic() as transaction:
        dept = createDepartment(9001, "9001")
        active, requested, sections = createRevision(dept)

        savePositionDraft(requested, [{"id": sections[0].id, "content": "<p>Edited duties</p>"}])

        assert reload(requested).status == "Drafted"
        assert reload(sections[0]).sectionContent == "<p>Edited duties</p>"
        assert reload(sections[1]).sectionContent == "<p>New learning</p>"   # not sent, not changed
        assert reload(active).status == "Active"
        assert [p.id for p in getToBeReviewedPosition(dept)] == [requested.id]

        # A draft can be saved again; ids sent as strings, as the browser may
        savePositionDraft(reload(requested), [{"id": str(sections[1].id), "content": "<p>Edited learning</p>"}])
        assert reload(requested).status == "Drafted"
        assert reload(sections[1]).sectionContent == "<p>Edited learning</p>"

        transaction.rollback()


@pytest.mark.integration
def test_savePositionDraft_rejectsBadSections():
    """
    Bad section data is refused with a PositionReviewError and nothing is saved,
    including edits to good sections sent in the same request.
    """
    with mainDB.atomic() as transaction:
        dept = createDepartment(9001, "9001")
        active, requested, sections = createRevision(dept)
        _, otherRequested, otherSections = createRevision(dept, code="S90002")

        badRequests = [
            [{"id": otherSections[0].id, "content": "<p>x</p>"}],   # another position's section
            [{"id": 999999999, "content": "<p>x</p>"}],             # section that does not exist
            [{"content": "<p>x</p>"}],                               # no id
            [{"id": "abc", "content": "<p>x</p>"}],                  # id is not a number
            [{"id": sections[0].id}],                                # no content
            [{"id": sections[0].id, "content": None}],               # content is not text
            ["not a dict"],
        ]
        for bad in badRequests:
            # A good edit first, so we can check it is rolled back with the bad one
            with pytest.raises(PositionReviewError):
                savePositionDraft(requested, [{"id": sections[1].id, "content": "<p>Should not stay</p>"}] + bad)

            assert reload(requested).status == "Requested", bad
            assert reload(sections[1]).sectionContent == "<p>New learning</p>", bad
            assert reload(otherSections[0]).sectionContent == "<p>New duties</p>", bad

        transaction.rollback()


@pytest.mark.integration
def test_updateSectionContents_ownership():
    """
    updateSectionContents only writes sections that belong to the given position.
    """
    with mainDB.atomic() as transaction:
        dept = createDepartment(9001, "9001")
        active, requested, sections = createRevision(dept)
        activeSection = PositionDescriptionSection.get(PositionDescriptionSection.position == active)

        with pytest.raises(PositionReviewError):
            updateSectionContents(requested, [{"id": activeSection.id, "content": "<p>x</p>"}])

        updateSectionContents(requested, [])   # nothing to do is fine
        updateSectionContents(requested, [{"id": sections[0].id, "content": "<p>ok</p>"}])
        assert reload(sections[0]).sectionContent == "<p>ok</p>"

        transaction.rollback()


@pytest.mark.integration
def test_approvePositionRevision():
    """
    Approve saves the edits, retires the old Active version and makes the revision
    Active, dated today and revised by the approving admin.
    """
    with mainDB.atomic() as transaction:
        dept = createDepartment(9001, "9001")
        active, requested, sections = createRevision(dept)

        approvePositionRevision(dept, requested, [{"id": sections[0].id, "content": "<p>Final duties</p>"}], ADMIN)

        old, new = reload(active), reload(requested)
        assert old.status == "Inactive"
        assert old.revisionDate.isoformat() == "2024-01-01"    # old row keeps its history
        assert new.status == "Active"
        assert new.revisionDate == date.today()
        assert new.revisedBy == "Test Admin"
        assert new.wls == 3
        assert reload(sections[0]).sectionContent == "<p>Final duties</p>"

        # Exactly one Active row for the code, and nothing left to review
        activeRows = PositionHistory.select().where(PositionHistory.positionCode == "S90001",
                                                    PositionHistory.status == "Active")
        assert [p.id for p in activeRows] == [requested.id]
        assert list(getToBeReviewedPosition(dept)) == []

        transaction.rollback()


@pytest.mark.integration
def test_approvePositionRevision_fromDraft():
    """
    The usual flow: Save (Drafted), then Approve.
    """
    with mainDB.atomic() as transaction:
        dept = createDepartment(9001, "9001")
        active, requested, sections = createRevision(dept)

        savePositionDraft(requested, [{"id": sections[0].id, "content": "<p>Draft duties</p>"}])
        approvePositionRevision(dept, reload(requested), [], ADMIN)

        assert reload(active).status == "Inactive"
        assert reload(requested).status == "Active"
        assert reload(sections[0]).sectionContent == "<p>Draft duties</p>"   # draft edit kept

        transaction.rollback()


@pytest.mark.integration
def test_approvePositionRevision_onlyOnce():
    """
    An approved revision cannot be saved or approved again, e.g. from a stale tab
    or a double click.
    """
    with mainDB.atomic() as transaction:
        dept = createDepartment(9001, "9001")
        active, requested, sections = createRevision(dept)
        approvePositionRevision(dept, requested, [], ADMIN)

        with pytest.raises(PositionReviewError):
            approvePositionRevision(dept, reload(requested), [], ADMIN)
        with pytest.raises(PositionReviewError):
            savePositionDraft(reload(requested), [])
        with pytest.raises(PositionReviewError):
            approvePositionRevision(dept, reload(active), [], ADMIN)   # retired row

        assert reload(requested).status == "Active"
        assert reload(active).status == "Inactive"

        transaction.rollback()


@pytest.mark.integration
def test_approvePositionRevision_isAllOrNothing():
    """
    If any part of an approval fails, nothing changes: the old version stays
    Active and no edits are saved.
    """
    with mainDB.atomic() as transaction:
        dept = createDepartment(9001, "9001")
        active, requested, sections = createRevision(dept)
        _, _, otherSections = createRevision(dept, code="S90002")

        with pytest.raises(PositionReviewError):
            approvePositionRevision(dept, requested,
                                    [{"id": sections[0].id, "content": "<p>Should not stay</p>"},
                                     {"id": otherSections[0].id, "content": "<p>x</p>"}],
                                    ADMIN)

        assert reload(active).status == "Active"
        assert reload(requested).status == "Requested"
        assert reload(sections[0]).sectionContent == "<p>New duties</p>"

        transaction.rollback()


@pytest.mark.integration
def test_approvePositionRevision_sameDayClash():
    """
    Two revisions of a code approved on the same day would break the unique index
    (positionCode, revisionDate, status) when the first is retired. That comes back
    as a PositionReviewError, not a crash, and nothing changes.
    """
    with mainDB.atomic() as transaction:
        dept = createDepartment(9001, "9001")
        today = date.today().isoformat()

        createPosition(dept, "S90001", "Inactive", today)   # already retired a version today
        active = createPosition(dept, "S90001", "Active", today)
        requested = createPosition(dept, "S90001", "Requested", "2025-06-01")

        with pytest.raises(PositionReviewError):
            approvePositionRevision(dept, requested, [], ADMIN)

        assert reload(active).status == "Active"
        assert reload(requested).status == "Requested"

        transaction.rollback()
