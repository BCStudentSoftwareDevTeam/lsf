from datetime import date

from peewee import IntegrityError

from app.models import mainDB
from app.models.positionDescriptionSection import PositionDescriptionSection
from app.logic.getPositions import getPosition


REVIEWABLE_STATUSES = ("Requested", "Drafted")


class PositionReviewError(Exception):
    """
    Raised when a position review cannot be saved or approved. The message is
    safe to show to the admin.
    """


def updateSectionContents(position, sections):
    """
    Writes the edited HTML of each description section back to the database.

    sections is a list of {"id": <section id>, "content": <html>} dicts, as sent by
    the review page. Every section must belong to the given position.
    """
    for item in sections:
        try:
            sectionId = int(item["id"])
            content = item["content"]
        except (KeyError, TypeError, ValueError):
            raise PositionReviewError("Each section needs an id and content.")
        if not isinstance(content, str):
            raise PositionReviewError(f"Section {sectionId} content must be text.")

        section = PositionDescriptionSection.get_or_none(PositionDescriptionSection.id == sectionId)
        if section is None or section.position_id != position.id:
            raise PositionReviewError(f"Section {sectionId} does not belong to position {position.positionCode}.")

        section.sectionContent = content
        section.save()


def _checkReviewable(position):
    if position.status not in REVIEWABLE_STATUSES:
        raise PositionReviewError(f"Position {position.positionCode} is {position.status}, not waiting for review.")


def savePositionDraft(position, sections):
    """
    Saves the admin's edits without approving them: the sections are updated and
    the position becomes Drafted, so it stays in the review list.
    """
    _checkReviewable(position)

    try:
        with mainDB.atomic():
            updateSectionContents(position, sections)
            position.status = "Drafted"
            position.save()
    except IntegrityError as e:
        # positionCode + revisionDate + status must be unique, e.g. a Drafted
        # row with this code and revision date already exists
        raise PositionReviewError(f"Position {position.positionCode} already has a draft for this revision date.") from e

    return position


def approvePositionRevision(dept, position, sections, approver):
    """
    Final step of a review: saves the edits, sets the current Active version of
    the position to Inactive, and makes this revision the Active one, revised
    today by the approving admin. All of it happens in one transaction.
    """
    _checkReviewable(position)

    try:
        with mainDB.atomic():
            updateSectionContents(position, sections)

            # Retire the old version before promoting the new one. Order matters
            # for the unique index: if the old Active row is also dated today,
            # promoting first would create two (code, today, Active) rows.
            previousPosition = getPosition(dept, position.positionCode, status="Active")
            if previousPosition:
                previousPosition.status = "Inactive"
                previousPosition.save()

            position.status = "Active"
            position.revisionDate = date.today()
            position.revisedBy = approver.fullName
            position.save()
    except IntegrityError as e:
        # positionCode + revisionDate + status must be unique, e.g. this code
        # was already approved or retired today
        raise PositionReviewError(f"Position {position.positionCode} already has a revision with this status today.") from e

    return position
