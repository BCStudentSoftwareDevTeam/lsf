$(document).ready(function () {

  // One entry per editable section: { sectionId, quill }
  const editors = [];

  // True when the admin has typed something that is not saved yet
  let isDirty = false;

  // Where to go after the "Unsaved changes" modal, if the admin chooses to leave
  let pendingHref = null;

  const actions = $("#reviewActions");
  const saveUrl = actions.data("save-url");
  const approveUrl = actions.data("approve-url");


  // ---- Editors ----

  document.querySelectorAll(".editor").forEach(function (element) {
    const quill = new Quill(element, { theme: "snow" });

    // Only edits made by the admin count; Quill's own setup does not
    quill.on("text-change", function (delta, oldDelta, source) {
      if (source === "user") {
        isDirty = true;
      }
    });

    editors.push({ sectionId: element.dataset.sectionId, quill: quill });
  });

  function collectSections() {
    return editors.map(function (editor) {
      return { id: editor.sectionId, content: editor.quill.root.innerHTML };
    });
  }


  // ---- Messages ----

  function showMessage(category, text) {
    const alert = $('<div class="alert alert-dismissible" role="alert">')
      .addClass("alert-" + category)
      .append('<button type="button" class="close" data-dismiss="alert" aria-label="Close"><span aria-hidden="true">&times;</span></button>')
      .append($("<span>").text(text));  // .text() so a server message can never inject HTML
    $("#reviewMessage").empty().append(alert);
  }

  function errorMessage(xhr) {
    if (xhr.responseJSON && xhr.responseJSON.message) {
      return xhr.responseJSON.message;
    }
    return "Something went wrong. Your changes were not saved, please try again.";
  }


  // ---- Talking to the server ----

  function postSections(url) {
    return $.ajax({
      method: "POST",
      url: url,
      contentType: "application/json",
      dataType: "json",
      data: JSON.stringify({ sections: collectSections() }),
    });
  }

  // Disable both buttons while a request is running, so a double click
  // cannot send it twice
  function setBusy(busy) {
    $("#savePositionBtn, #approvePositionBtn, #confirmApproveBtn, #saveAndLeaveBtn").prop("disabled", busy);
  }

  function markDrafted() {
    const heading = $("h3").first();
    if (heading.find(".label-warning").length === 0) {
      heading.append(' <span class="label label-warning" title="Saved but not approved yet">Drafted</span>');
    }
  }


  // ---- Save ----

  $("#savePositionBtn").on("click", function () {
    setBusy(true);
    postSections(saveUrl)
      .done(function (response) {
        isDirty = false;
        markDrafted();
        showMessage("success", response.message);
      })
      .fail(function (xhr) {
        showMessage("danger", errorMessage(xhr));
      })
      .always(function () {
        setBusy(false);
      });
  });


  // ---- Approve (after the confirmation modal) ----

  $("#confirmApproveBtn").on("click", function () {
    setBusy(true);
    postSections(approveUrl)
      .done(function (response) {
        isDirty = false;  // so leaving the page does not trigger the warning
        window.location.href = response.redirect;
      })
      .fail(function (xhr) {
        $("#approveModal").modal("hide");
        showMessage("danger", errorMessage(xhr));
        setBusy(false);
      });
  });


  // ---- Leaving with unsaved changes ----

  // Links inside the app: show our own modal, which can offer to save
  $(document).on("click", "a[href]", function (event) {
    if (!isDirty) return;

    const href = this.getAttribute("href");
    const opensElsewhere = this.target === "_blank" || event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0;
    const isNotNavigation = href.startsWith("#") || href.startsWith("javascript:") || $(this).is("[data-toggle]");
    if (opensElsewhere || isNotNavigation) return;

    event.preventDefault();
    pendingHref = this.href;
    $("#unsavedModal").modal("show");
  });

  $("#leaveWithoutSavingBtn").on("click", function () {
    isDirty = false;
    window.location.href = pendingHref;
  });

  $("#saveAndLeaveBtn").on("click", function () {
    setBusy(true);
    postSections(saveUrl)
      .done(function () {
        isDirty = false;
        window.location.href = pendingHref;
      })
      .fail(function (xhr) {
        $("#unsavedModal").modal("hide");
        showMessage("danger", errorMessage(xhr));
        setBusy(false);
      });
  });

  // Refresh, back button, typing a URL or closing the tab: browsers only allow
  // their own generic "Leave site?" prompt here, there is no way to add a Save button
  window.addEventListener("beforeunload", function (event) {
    if (isDirty) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
});
