
$(function () {
    const form = $("#positionImportForm");
    const result = $("#importResult");
    const buttons = $("#importSelectedButton, #importAllButton");

    const filters = $("#importFilters");
    const connectionForm = $("#boxConnectionForm");
    const connectionButton = $("#boxConnectionButton");
    const connectButton = $("#connectBoxButton");
    const connectionStatus = $("#boxConnectionStatus");
    const connectionError = $("#boxConnectionError");
    const boxModal = $("#boxModal");
    const csrfToken = form.find('input[name="csrf_token"]').val();

    let credentials = null;
    let importing = false;
    let connecting = false;

    function updateControls() {
        filters.prop("disabled", !credentials || importing || connecting);
        buttons.prop("disabled", !credentials || importing || connecting);
        connectionButton.prop("disabled", importing || connecting);
    }

    function setConnection(isConnected) {
        connectionStatus
            .removeClass("alert-success alert-warning")
            .addClass(isConnected ? "alert-success" : "alert-warning")
            .text(isConnected
                ? "Connected to Box."
                : "The application is not connected to Box. Connect to Box before importing documents.");
        connectionButton.text(isConnected ? "Change Box Connection" : "Connect to Box");
        updateControls();
    }

    function showConnectionError(message) {
        connectionError.removeClass("hidden").text(message);
    }

    boxModal.on("hide.bs.modal", function (event) {
        if (connecting) {
            event.preventDefault();
        }
    });

    boxModal.on("hidden.bs.modal", function () {
        connectionForm[0].reset();
        connectionError.addClass("hidden").empty();
    });

    connectionForm.on("submit", function (event) {
        event.preventDefault();

        if (connecting || importing) {
            return;
        }

        const candidate = {
            boxClientID: $("#boxClientID").val().trim(),
            boxClientSecret: $("#boxClientSecret").val().trim(),
            boxAccessToken: $("#boxAccessToken").val().trim(),
            boxFolderID: $("#boxFolderID").val().trim()
        };

        connecting = true;
        updateControls();
        connectionError.addClass("hidden").empty();
        connectButton.prop("disabled", true).text("Connecting…");
        connectionForm.find("input, [data-dismiss='modal']").prop("disabled", true);

        $.ajax({
            url: connectionForm.attr("action"),
            type: "POST",
            contentType: "application/json",
            dataType: "json",
            data: JSON.stringify(candidate),
            headers: csrfToken ? { "X-CSRFToken": csrfToken } : {}
        })
        .done(function (response) {
            if (!response.connected) {
                showConnectionError("Unable to verify the Box connection.");
                return;
            }

            credentials = candidate;
            result.empty().removeClass("alert alert-info alert-success alert-warning alert-danger");
            setConnection(true);
        })
        .fail(function (xhr) {
            showConnectionError(
                (xhr.responseJSON && xhr.responseJSON.error)
                || "Unable to connect to Box. Please try again."
            );
        })
        .always(function () {
            connecting = false;
            connectButton.prop("disabled", false).text("Connect");
            connectionForm.find("input, [data-dismiss='modal']").prop("disabled", false);
            updateControls();

            if (credentials === candidate) {
                boxModal.modal("hide");
            }
        });
    });

    // Credentials are deliberately never written to cookies, Web Storage or the Flask session.
    setConnection(false);

    function showError(message) {
        result
            .empty()
            .removeClass("alert-info alert-success alert-warning")
            .addClass("alert alert-danger")
            .text(message);
    }

    function runImport(importAll) {
        if (importing || connecting) {
            return;
        }

        if (!credentials) {
            showError("Connect to Box before importing documents.");
            return;
        }

        const revisionStart = $("#importRevisionStart").val();
        const revisionEnd = $("#importRevisionEnd").val();

        if (!importAll) {
            if (
                !$("#importRevisionStart")[0].reportValidity()
                || !$("#importRevisionEnd")[0].reportValidity()
            ) {
                return;
            }

            if (
                revisionStart
                && revisionEnd
                && revisionStart > revisionEnd
            ) {
                showError(
                    "The start date must be on or before the end date."
                );
                return;
            }
        }

        const payload = Object.assign({}, credentials, {
            departmentID: importAll
                ? ""
                : $("#importDepartment").val(),

            wls: importAll
                ? ""
                : $("#importWls").val(),

            revisionStart: importAll ? "" : revisionStart,
            revisionEnd: importAll ? "" : revisionEnd
        });

        importing = true;
        updateControls();
        form.attr("aria-busy", "true");

        result
            .empty()
            .removeClass("alert-success alert-danger alert-warning")
            .addClass("alert alert-info")
            .text("Importing documents from Box. Please wait…");

        $.ajax({
            url: form.attr("action"),
            type: "POST",
            contentType: "application/json",
            dataType: "json",
            data: JSON.stringify(payload),
            headers: csrfToken
                ? { "X-CSRFToken": csrfToken }
                : {}
        })
        .done(function (response) {
            result
                .empty()
                .removeClass("alert-info alert-success alert-danger alert-warning")
                .addClass(
                    response.failed > 0
                        ? "alert-warning"
                        : "alert-success"
                );

            $("<p>")
                .text(
                    `Imported: ${response.imported}. ` +
                    `Already existing: ${response.existing}. ` +
                    `Outside filters: ${response.filtered}. ` +
                    `Failed: ${response.failed}.`
                )
                .appendTo(result);

            if (response.errors && response.errors.length > 0) {
                const errorList = $("<ul>");

                response.errors.forEach(function (error) {
                    $("<li>")
                        .text(`${error.file}: ${error.message}`)
                        .appendTo(errorList);
                });

                result.append(errorList);
            }
        })
        .fail(function (xhr) {
            const message = (
                xhr.responseJSON
                && xhr.responseJSON.error
            ) || (
                "The connection was interrupted or the import failed. " +
                "Some documents may already have been imported. " +
                "Existing revisions will be skipped when you retry."
            );

            if (xhr.responseJSON && xhr.responseJSON.boxConnected === false) {
                credentials = null;
                setConnection(false);
            }

            showError(message);
        })
        .always(function () {
            importing = false;
            updateControls();
            form.removeAttr("aria-busy");
        });
    }

    form.on("submit", function (event) {
        event.preventDefault();
        runImport(false);
    });

    $("#importAllButton").on("click", function () {
        runImport(true);
    });
});
