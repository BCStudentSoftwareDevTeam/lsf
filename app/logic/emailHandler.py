from flask import Flask, request
from flask_mail import Mail, Message
from app.models.emailTemplate import*
from app.models.laborReleaseForm import*
from app.models.laborStatusForm import*
from app.models.overloadForm import*
from app.models.formHistory import*
from app.models.supervisor import*
from app.models.user import*
from app.models.status import*
from app.models.student import*
from app.models.department import Department
from app.models.activePosition import ActivePosition
from datetime import datetime
from app.models.emailTracker import *
import string
import re
from html import escape
from app import app
import os
from datetime import datetime, date


class emailHandler():
    def __init__(self, formHistoryKey, adjustmentHistoryKeys=None):
        self.mail = Mail(app)

        self.formHistory = FormHistory.get(FormHistory.formHistoryID == formHistoryKey)
        self.laborStatusForm = self.formHistory.formID
        self.term = self.laborStatusForm.termCode
        self.student = self.laborStatusForm.studentSupervisee
        self.studentEmail = self.student.STU_EMAIL
        self.creatorEmail = self.formHistory.createdBy.email
        self.supervisorEmail = self.laborStatusForm.supervisor.EMAIL
        self.date = self.laborStatusForm.startDate.strftime("%m/%d/%Y")
        self.weeklyHours = str(self.laborStatusForm.weeklyHours)
        self.contractHours = str(self.laborStatusForm.contractHours)
        self.adminName = ""
        self.positions = LaborStatusForm.select().where(LaborStatusForm.termCode == self.term, LaborStatusForm.studentSupervisee == self.student)
        self.supervisors = []
        for position in self.positions:
            self.supervisors.append(position.supervisor)

        if not self.term.isBreak:
            try:
                ayTermCode = str(self.laborStatusForm.termCode.termCode)[:-2] + '00'
                self.primaryEmail = None
                self.primaryForm = None
                self.primaryForm = FormHistory.select().join_from(FormHistory, LaborStatusForm) \
                                              .join_from(FormHistory, HistoryType).join_from(FormHistory, Status) \
                                              .where((FormHistory.formID.jobType == "Primary") &
                                                     (FormHistory.formID.studentSupervisee == self.laborStatusForm.studentSupervisee) &
                                                     ((FormHistory.formID.termCode == self.laborStatusForm.termCode) | (FormHistory.formID.termCode == ayTermCode)) &
                                                     (FormHistory.historyType.historyTypeName == "Labor Status Form") &
                                                     ~(FormHistory.status.statusName % "Denied%")).get()
                self.primaryEmail = self.primaryForm.formID.supervisor.EMAIL
            except DoesNotExist:
                # This case happens from some of the old data
                pass

        self.link = ""
        self.releaseReason = ""
        self.releaseDate = ""
        self.adjustmentField = ""
        self.newAdjustmentField = ""
        self.oldAdjustmentField = ""
        self.adjustmentDetails = []

        # generating a confirmation link for student approval
        self.confirmationLink = ""
        if self.laborStatusForm.confirmationToken:
            self.confirmationLink = f"{request.host_url}studentResponse/confirm?token={self.laborStatusForm.confirmationToken}"


        if adjustmentHistoryKeys:
            adjustment_histories = [
                FormHistory.get(FormHistory.formHistoryID == history_key)
                for history_key in adjustmentHistoryKeys
            ]
        else:
            adjustment_histories = [self.formHistory]

        field_labels = {
            "supervisor": "Supervisor",
            "department": "Department",
            "position": "Position",
            "weeklyHours": "Weekly hours",
            "contractHours": "Contract hours",
            "startDate": "Start date",
            "endDate": "End date",
        }
        for history in adjustment_histories:
            adjustment = history.adjustedForm
            if not adjustment:
                continue

            field_adjusted = adjustment.fieldAdjusted
            label = field_labels.get(field_adjusted, field_adjusted)
            old_value = str(adjustment.oldValue)
            new_value = str(adjustment.newValue)

            if field_adjusted == "supervisor":
                newSupervisor = Supervisor.select().where(Supervisor.ID == self.formHistory.adjustedForm.newValue)
                old_supervisor = history.formID.supervisor
                old_value = "{} {}".format(
                    old_supervisor.FIRST_NAME, old_supervisor.LAST_NAME
                )
                new_value = "{} {}".format(
                    newSupervisor.FIRST_NAME, newSupervisor.LAST_NAME
                )
            elif field_adjusted == "position":
                currentPosition = (ActivePosition.select().where(ActivePosition.POSN_CODE == self.formHistory.adjustedForm.oldValue).first())
                newPosition = (ActivePosition.select().where(ActivePosition.POSN_CODE == self.formHistory.adjustedForm.newValue).first())
                old_value = "{} ({})".format(
                    currentPosition.POSN_TITLE, currentPosition.WLS
                )
                new_value = "{} ({})".format(
                    newPosition.POSN_TITLE, newPosition.WLS
                )
            elif field_adjusted == "department":
                old_value = Department.get(
                    Department.ORG == adjustment.oldValue
                ).DEPT_NAME
                new_value = Department.get(
                    Department.ORG == adjustment.newValue
                ).DEPT_NAME

            self.adjustmentDetails.append((label, old_value, new_value))

        if self.adjustmentDetails:
            self.adjustmentField, self.oldAdjustmentField, self.newAdjustmentField = (
                self.adjustmentDetails[0]
            )

        try:
            self.releaseDate = self.formHistory.releaseForm.releaseDate.strftime("%m/%d/%Y")
            self.releaseReason = self.formHistory.releaseForm.reasonForRelease

        except Exception as e:
            # The error you should get when the form is not a release form
            # is the 'AttributeError' error. We expect to get the 'AttributeError',
            # but if we get anything else then we want to print the error
            if e.__class__.__name__ != "AttributeError":
                print(e)

    def send(self, message: Message):
        if app.config['ENV'] == 'production' or app.config['ALWAYS_SEND_MAIL']:

            # If we have set an override address
            if app.config['MAIL_OVERRIDE_ALL']:
                message.html = "<b>Original message intended for {}.</b><br>".format(", ".join(message.recipients)) + message.html
                message.recipients = [app.config['MAIL_OVERRIDE_ALL']]

            message.reply_to = app.config["REPLY_TO_ADDRESS"]
            self.mail.send(message)

        elif app.config['ENV'] == 'testing':
            # TODO: we really should have a way to check that we're sending emails that doesn't spam the logs
            pass
        else:
            print("ENV: {}. Email not sent to {}, subject '{}'.".format(app.config['ENV'], message.recipients, message.subject))



    # The methods of this class each handle a different email situation. Some of the methods need to handle
    # "primary" and "secondary" forms differently, but a majority do not need to differentiate between the two.
    # Every method will use the replaceText and sendEmail methods to accomplish the email sending.
    # The email templates are stored inside of the emailHandler model, and depending on which email template
    # is pulled from the model, and replaceText method will replace the neccesary keywords with the correct data.
    # The sendEmail method will handle all of the email sending once the email template has been populated.
    def laborStatusFormSubmitted(self):

        # Submit the forms for secondary, break, and regular
        if self.laborStatusForm.jobType == 'Secondary':
            if self.term.isBreak:
                if len(list(self.positions)) > 1:
                    self.checkRecipient("Break Labor Status Form Submitted For Student",
                                        "Break Labor Status Form Submitted For Supervisor on Additional LSF")
                else:
                    self.checkRecipient("Break Labor Status Form Submitted For Student",
                                     "Break Labor Status Form Submitted For Supervisor")
            else:
                self.checkRecipient("Labor Status Form Submitted For Student",
                                    False,
                                    "Secondary Position Labor Status Form Submitted")
        else:
            self.checkRecipient("Labor Status Form Submitted For Student",
                          "Primary Position Labor Status Form Submitted")

    def laborStatusFormExpired(self):
        """
        Sends email to labor supervisor and student when LSF is expired.
        """

        lsfID = self.laborStatusForm.laborStatusFormID
        expired = self.laborStatusForm.isExpired
        if not expired:
            return

        supervisorTemplate = EmailTemplate.get_or_none(
            EmailTemplate.purpose == "Email when Labor Status Form is expired to Supervisor"
        )
        studentTemplate = EmailTemplate.get_or_none(
            EmailTemplate.purpose == "Email when Labor Status Form is expired to Student"
        )
        if not supervisorTemplate or not studentTemplate:
            return

        try:
            alreadySent = (EmailTracker
                            .select()
                            .where(
                                (EmailTracker.formID == lsfID) &
                                ((EmailTracker.subject == supervisorTemplate.subject) | (EmailTracker.subject == studentTemplate.subject)) &
                                (EmailTracker.date == date.today())  
                            )
                            .exists())
            if alreadySent:
                return

        except Exception as e:
            print(f"Check failed for LSF{lsfID}: {e}. Proceeding to send.")
        
        self.checkRecipient(
            studentEmailPurpose=studentTemplate.purpose,
            emailPurpose=supervisorTemplate.purpose,
            secondaryEmailPurpose=None
        )

    def laborStatusFormApproved(self):
        if self.laborStatusForm.jobType == 'Secondary':
            if self.term.isBreak:
                self.checkRecipient("Break Labor Status Form Approved For Student",
                                    "Break Labor Status Form Approved For Supervisor")
            else:
                self.checkRecipient("Labor Status Form Approved For Student",
                                    "Secondary Position Labor Status Form Approved")
        else:
            self.checkRecipient("Labor Status Form Approved For Student",
                          "Primary Position Labor Status Form Approved")

    def laborStatusFormRejected(self):
        if self.laborStatusForm.jobType  == 'Secondary':
            if self.term.isBreak:
                self.checkRecipient("Break Labor Status Form Rejected For Student",
                                    "Break Labor Status Form Rejected For Supervisor")
            else:
                self.checkRecipient("Labor Status Form Rejected For Student",
                                    "Secondary Position Labor Status Form Rejected")
        else:
            self.checkRecipient("Labor Status Form Rejected For Student",
                          "Primary Position Labor Status Form Rejected")

    def laborStatusFormAdjusted(self,newSupervisor: str | None = None):
        if newSupervisor:
            self.supervisorEmail = (Supervisor.get(Supervisor.ID == newSupervisor).EMAIL)
        self.checkRecipient("Labor Status Form Adjusted For Student",
                      "Labor Status Form Adjusted For Supervisor")

    def _renderAdjustmentDetails(self):
        details = "".join(
            "<p><strong>{}:</strong> {} &rarr; {}</p>".format(
                escape(label), escape(old), escape(new)
            )
            for label, old, new in self.adjustmentDetails
        )
        return "<p><strong>Adjustment details:</strong></p>" + details

    def _replaceMultipleAdjustmentDetails(self, form):
        details = self._renderAdjustmentDetails()
        if "@@AdjustmentDetails@@" in form:
            return form.replace("@@AdjustmentDetails@@", details)

        legacy_section = re.compile(
            r"<p><strong>Adjustment details:</strong></p>\s*"
            r"<p>Field changed:.*?</p>\s*"
            r"<p>Changed from:.*?</p>\s*"
            r"<p>Changed to:.*?</p>",
            re.DOTALL,
        )
        form, section_count = legacy_section.subn(details, form, count=1)
        if section_count:
            return form

        form = re.sub(
            r"<p>.*?@@(?:AdjustmentField|CurrentAdjustmentField|NewAdjustmentField)@@.*?</p>",
            "",
            form,
            flags=re.DOTALL,
        )
        signoff = "<p>Sincerely,</p>"
        if signoff in form:
            return form.replace(signoff, details + signoff, 1)
        return form + details

    def laborReleaseFormSubmitted(self, adminUserName=None, adminName=None):
        self.adminName = adminName
        self.adminEmail = adminUserName + "@berea.edu"
        emailTemplate = EmailTemplate.get(EmailTemplate.purpose == "Labor Release Form Admin Notification") 
        self.checkRecipient(False, "Labor Release Form Submitted For Supervisor")
        self.sendEmail(emailTemplate, "admin")

    def laborReleaseFormApproved(self):
        self.checkRecipient("Labor Release Form Approved For Student",
                      "Labor Release Form Approved For Supervisor")


    def laborReleaseFormRejected(self):
        self.checkRecipient("Labor Release Form Rejected For Student",
                      "Labor Release Form Rejected For Supervisor")

    def LaborOverLoadFormSubmitted(self, link):
        """
        For the student email, the process will work as such:
        First, the student UI HTML shell will be populated with the necessary data.
        Once populated, the HTML shell will be converted into a link. This link
        will then be used to replace the keyword "@@link@@" in the email template.
        Once this is finished, the email can then be sent.
        """
        self.link = link
        self.checkRecipient("Labor Overload Form Submitted For Student",
                      "Labor Overload Form Submitted For Supervisor")

    def LaborOverloadFormStudentReminder(self,link):
        self.link = link
        self.checkRecipient("Labor Overload Form Submitted For Student")

    def LaborOverloadFormWithdrawn(self):
        self.checkRecipient("Labor Overload Form Withdrawn For Student",
                            "Labor Overload Form Withdrawn For Supervisor")

    def LaborOverLoadFormSubmittedNotification(self):
        """
        Confirmation emails that will be sent after the student has submitted their
        reason for the overload form
        """
        self.checkRecipient("Labor Overload Form Submitted Notification For Labor Office")

    def LaborOverLoadFormApproved(self):
        self.checkRecipient("Labor Overload Form Approved For Student",
                      "Labor Overload Form Approved For Supervisor",
                      "Labor Overload Form Approved For Financial Aid")

    def LaborOverLoadFormRejected(self):
        self.checkRecipient("Labor Overload Form Rejected For Student",
                            "Labor Overload Form Rejected For Supervisor",
                            "Labor Overload Form Rejected For Financial Aid")

    def notifyAdditionalLaborStatusFormSubmittedForBreak(self):
        # This is the submission
        self.checkRecipient(False, False, "Break Labor Status Form Submitted For Additional Supervisor")

    # Depending on the department specified, this method will send an email to either SASS or Financial Aid office
    # to notify them about the overload applocation they need to approve
    def overloadVerification(self, dept, link):
        """
        For the departments email, the process will work as such:
        First, the departments UI HTML shell will be populated with the neccesary data.
        Once populated, the HTML shell will be converted into a link. This link
        will then be used to replace the keyword "@@link@@" in the email template.
        Once this is finished, the email can then be sent.
        """
        # In order to keep track of when emails to 'SAAS' and 'Financial Aid'
        # are sent, the EmailTracker will create a new entry that points back to
        # the LSF form the email is being created for.
        self.link = link
        emailList = []
        if dept == "SAAS":
            admins = User.select(User.username).where(User.isSaasAdmin == True)
            for admin in admins:
                emailList.append(admin.username + "@berea.edu")
        elif dept == "Financial Aid":
            emailList.append(app.config["financial_aid"]["email"])
        emailTemplateID = EmailTemplate.get(EmailTemplate.purpose == "SAAS and Financial Aid Office")
        message = Message(emailTemplateID.subject, recipients=emailList)
        newEmailTracker = EmailTracker.create(
                        formID = self.laborStatusForm.laborStatusFormID,
                        date = datetime.today().strftime('%Y-%m-%d'),
                        recipient = dept,
                        template = emailTemplateID,
                        )
        message.html = self.replaceText(emailTemplateID.body)

        self.send(message)

    # The function below was commented out becasuse there is no email template with the purpose "Labor Admin Notification"
    # Since an admin can still see the decision from SAAS or Financial Aid in the pending Overload Form Modal,
    # this function didn't seem neccesary but if we want to implement it, we just need to create a email template with that purpose
    # and uncomment lines 116 and 117 in financialAidOverload.py

    # def verifiedOverloadNotification(self):
    #     """ This email will be sent to Labor Admin when SAAS or Financial Aid Make
    #     a decision on an overload form"""
    #     message = Message("Verified Labor Overload Form Notification",
    #                 recipients=[""]) # TODO: Labor Admin email
    #     emailTemplateID = EmailTemplate.get(EmailTemplate.purpose == "Labor Admin Notification")
    #     newEmailTracker = EmailTracker.create(
    #                     formID = self.laborStatusForm.laborStatusFormID,
    #                     date = datetime.today().strftime('%Y-%m-%d'),
    #                     recipient = 'Labor Office',
    #                     subject = emailTemplateID.subject
    #                     )
    #     message.html = self.replaceText(emailTemplateID.body)
    #
    #     self.send(message)

    def checkRecipient(self, studentEmailPurpose=False, emailPurpose=False, secondaryEmailPurpose=False):
        """
        This method will take in two to three inputs of email purposes. An email to the student is always sent.
        The method then checks whether to send the email to only the primary or both the primary and secondary supervisors.
        The method sendEmail is then called to handle the actual sending of the emails.
        """
        if studentEmailPurpose:
            studentEmail = EmailTemplate.get(EmailTemplate.purpose == studentEmailPurpose)
            self.sendEmail(studentEmail, "student")
        if emailPurpose or secondaryEmailPurpose:
            if self.laborStatusForm.jobType == 'Secondary':
                if secondaryEmailPurpose:
                    secondaryEmail = EmailTemplate.get(EmailTemplate.purpose == secondaryEmailPurpose)
                    self.sendEmail(secondaryEmail, "secondary")
                else:
                    primaryEmail = EmailTemplate.get(EmailTemplate.purpose == emailPurpose)
                    self.sendEmail(primaryEmail, "supervisor")
            else:
                primaryEmail = EmailTemplate.get(EmailTemplate.purpose == emailPurpose)
                if primaryEmail.audience == "Labor Office":
                    self.sendEmail(primaryEmail, "Labor Office")
                else:
                    self.sendEmail(primaryEmail, "supervisor")

    # Depending on the parameter 'sendTo', this method will send the email either to the Primary, Secondary, or the Student
    def sendEmail(self, template, sendTo):
        
        formTemplate = template.body
        formTemplate = self.replaceText(formTemplate)
        if sendTo == "student":
            message = Message(template.subject, recipients = [self.studentEmail])
            recipient = 'Student'
        elif sendTo == "secondary":
            if self.term.isBreak:
                supervisorEmails = []
                for supervisor in self.supervisors:
                    supervisorEmails.append(supervisor.EMAIL)
                supervisorEmails = supervisorEmails[:-1]
                message = Message(template.subject,
                    recipients=supervisorEmails)
                recipient = 'Secondary Supervisor'
            else:
                message = Message(template.subject, recipients=[self.supervisorEmail, self.primaryEmail])
                recipient = 'Primary Supervisor'
        elif sendTo == "Labor Office":
            message = Message(template.subject,
                recipients=[""]) #TODO: Email for the Labor Office
            recipient = 'Labor Office'
        elif sendTo == 'supervisor':
            message = Message(template.subject,
                recipients=[self.supervisorEmail])
            recipient = 'Primary Supervisor'
        elif sendTo == "admin":
            message = Message(template.subject, recipients=[self.adminEmail])
            recipient = 'Admin'
        message.html = formTemplate
        
        newEmailTracker = EmailTracker.create(
                        formID = self.laborStatusForm.laborStatusFormID,
                        date = datetime.today().strftime('%Y-%m-%d'),
                        recipient = recipient,
                        template = template.emailTemplateID,
                        recipientEmails = ",".join(message.recipients),
                        body = formTemplate,
                        )
        self.send(message)

    # This method is responsible for replacing the keyword form the templates in the database with the data in the laborStatusForm
    def replaceText(self, form):
        form = form.replace("@@Creator@@", self.formHistory.createdBy.fullName)
        # 'Supervisor' is the supervisor on the current laborStatusForm that correspond to the formID we passed in when creating the class
        form = form.replace("@@Supervisor@@", self.laborStatusForm.supervisor.FIRST_NAME + " " + self.laborStatusForm.supervisor.LAST_NAME)
        form = form.replace("@@Student@@", self.laborStatusForm.studentSupervisee.FIRST_NAME + " " + self.laborStatusForm.studentSupervisee.LAST_NAME)
        form = form.replace("@@StudB@@", self.laborStatusForm.studentSupervisee.ID)
        form = form.replace("@@Position@@", self.laborStatusForm.POSN_CODE+ ", " + self.laborStatusForm.POSN_TITLE)
        form = form.replace("@@Department@@", self.laborStatusForm.department.DEPT_NAME)
        form = form.replace("@@WLS@@", self.laborStatusForm.WLS)
        form = form.replace("@@Term@@", self.term.termName)
        form = form.replace("@@Admin@@", self.adminName)
        if self.formHistory.rejectReason:
            form = form.replace("@@RejectReason@@", self.formHistory.rejectReason)
        if self.laborStatusForm.weeklyHours != None:
            form = form.replace("@@Hours@@", self.weeklyHours)
        else:
            form = form.replace("@@Hours@@", self.contractHours)
        if self.term.isBreak:
            previousSupervisorNames = ""
            for supervisor in self.supervisors[:-1]:
                previousSupervisorNames += supervisor.FIRST_NAME + " " + supervisor.LAST_NAME + ", "
            previousSupervisorNames = previousSupervisorNames[:-2]
            form = form.replace("@@PreviousSupervisor(s)@@", previousSupervisorNames)
        elif self.primaryForm:
            # 'Primary Supervisor' is the primary supervisor of the student who's laborStatusForm is passed in the initializer
            form = form.replace("@@PrimarySupervisor@@", self.primaryForm.formID.supervisor.FIRST_NAME + " " + self.primaryForm.formID.supervisor.LAST_NAME)

        has_adjustment_details_placeholder = "@@AdjustmentDetails@@" in form
        if self.adjustmentDetails:
            if len(self.adjustmentDetails) > 1:
                form = self._replaceMultipleAdjustmentDetails(form)
            elif has_adjustment_details_placeholder:
                form = form.replace(
                    "@@AdjustmentDetails@@", self._renderAdjustmentDetails()
                )

        if (
            self.formHistory.adjustedForm
            and len(self.adjustmentDetails) <= 1
            and not has_adjustment_details_placeholder
        ):
            adjustment_placeholders = (
                "@@AdjustmentField@@",
                "@@CurrentAdjustmentField@@",
                "@@NewAdjustmentField@@",
            )
            has_adjustment_placeholders = all(
                placeholder in form for placeholder in adjustment_placeholders
            )
            form = form.replace("@@AdjustmentField@@", self.adjustmentField)
            form = form.replace("@@NewAdjustmentField@@", self.newAdjustmentField)
            form = form.replace("@@CurrentAdjustmentField@@", self.oldAdjustmentField)
            if not has_adjustment_placeholders:
                adjustment_details = (
                    "<p><strong>Adjustment details:</strong></p>"
                    "<p>Field changed: <strong>{}</strong></p>"
                    "<p>Changed from: <strong>{}</strong></p>"
                    "<p>Changed to: <strong>{}</strong></p>"
                ).format(
                    self.adjustmentField,
                    self.oldAdjustmentField,
                    self.newAdjustmentField,
                )
                signoff = "<p>Sincerely,</p>"
                if signoff in form:
                    form = form.replace(signoff, adjustment_details + signoff, 1)
                else:
                    form += adjustment_details
        form = form.replace("@@SupervisorEmail@@", self.supervisorEmail)
        form = form.replace("@@Date@@", self.date)
        form = form.replace("@@ReleaseReason@@", self.releaseReason)
        form = form.replace("@@ReleaseDate@@", self.releaseDate)
        form = form.replace("@@link@@", self.link)
        form = form.replace("@@StudentConfirmationLink@@", self.confirmationLink)
        if self.laborStatusForm.studentExpirationDate: # handle old cases where we might not have a date
            form = form.replace("@@StudentConfirmationExpiration@@", self.laborStatusForm.studentExpirationDate.strftime("%B %d, %Y"))
        return(form)
 