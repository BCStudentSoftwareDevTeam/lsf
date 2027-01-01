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

    let connected = connectionStatus.attr("data-connected") === "true";
    let importing = false;
    let connecting = false;

    function updateControls() {
        filters.prop("disabled", !connected || importing || connecting);
        buttons.prop("disabled", !connected || importing || connecting);
        connectionButton.prop("disabled", importing || connecting);
    }

    function setConnection(isConnected) {
        connected = isConnected;

        connectionStatus
            .attr("data-connected", String(isConnected))
            .removeClass("text-success text-danger")
            .addClass(isConnected ? "text-success" : "text-danger")
            .text(isConnected
                ? "Connected to Box."
                : "The application is not connected to Box. Connect to Box before importing documents.");

        connectionButton.text(isConnected ? "Change Box Connection" : "Connect to Box");
        updateControls();
    }

    function flashMessage(message, status) {
        // Escape dynamic text because msgFlash inserts HTML.
        msgFlash($("<div>").text(message).html(), status);
    }

    function showConnectionError(message) {
        connectionError.removeClass("hidden").text(message);
        flashMessage(message, "fail");
    }

    function showError(message) {
        result.empty().removeClass("text-muted");
        flashMessage(message, "fail");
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

        const credentials = {
            boxClientID: $("#boxClientID").val().trim(),
            boxClientSecret: $("#boxClientSecret").val().trim(),
            boxAccessToken: $("#boxAccessToken").val().trim(),
            boxFolderID: $("#boxFolderID").val().trim()
        };

        let connectionSaved = false;
        connecting = true;

        updateControls();
        connectionError.addClass("hidden").empty();
        connectButton.prop("disabled", true).text("Connecting...");
        connectionForm.find("input, [data-dismiss='modal']").prop("disabled", true);

        $.ajax({
            url: connectionForm.attr("action"),
            type: "POST",
            contentType: "application/json",
            dataType: "json",
            data: JSON.stringify(credentials),
            headers: csrfToken ? { "X-CSRFToken": csrfToken } : {}
        })
        .done(function (response) {
            if (!response.connected) {
                showConnectionError("Unable to verify the Box connection.");
                return;
            }

            connectionSaved = true;
            result.empty();
            setConnection(true);
        })
        .fail(function (xhr) {
            const message = (xhr.responseJSON && xhr.responseJSON.error)
                || "Unable to connect to Box. Please try again.";

            showConnectionError(message);
        })
        .always(function () {
            connecting = false;

            connectButton.prop("disabled", false).text("Connect");
            connectionForm.find("input, [data-dismiss='modal']").prop("disabled", false);
            updateControls();

            if (connectionSaved) {
                boxModal.one("hidden.bs.modal", function () {
                    flashMessage("Successfully connected to Box.", "success");
                });

                boxModal.modal("hide");
            }
        });
    });

    function runImport(importAll) {
        if (importing || connecting) {
            return;
        }

        if (!connected) {
            showError("Connect to Box before importing documents.");
            return;
        }

        const revisionStart = $("#importRevisionStart").val();
        const revisionEnd = $("#importRevisionEnd").val();

        if (!importAll) {
            if (!$("#importRevisionStart")[0].reportValidity() || !$("#importRevisionEnd")[0].reportValidity()) {
                return;
            }

            if (revisionStart && revisionEnd && revisionStart > revisionEnd) {
                showError("The start date must be on or before the end date.");
                return;
            }
        }

        const payload = {
            departmentID: importAll ? "" : $("#importDepartment").val(),
            wls: importAll ? "" : $("#importWls").val(),
            revisionStart: importAll ? "" : revisionStart,
            revisionEnd: importAll ? "" : revisionEnd
        };

        importing = true;

        updateControls();
        form.attr("aria-busy", "true");
        result.empty().addClass("text-muted").text("Importing documents from Box. Please wait...");

        $.ajax({
            url: form.attr("action"),
            type: "POST",
            contentType: "application/json",
            dataType: "json",
            data: JSON.stringify(payload),
            headers: csrfToken ? { "X-CSRFToken": csrfToken } : {}
        })
        .done(function (response) {
            result.empty().removeClass("text-muted");

            const message = `Imported: ${response.imported}. ` +
                            `Already existing: ${response.existing}. ` +
                            `Outside filters: ${response.filtered}. ` +
                            `Failed: ${response.failed}.`;

            flashMessage(message, response.failed > 0 ? "warning" : "success");

            if (response.errors && response.errors.length > 0) {
                $("<p>").text("Documents that could not be imported:").appendTo(result);

                const errorList = $("<ul>").addClass("text-danger");

                response.errors.forEach(function (error) {
                    $("<li>").text(`${error.file}: ${error.message}`).appendTo(errorList);
                });

                result.append(errorList);
            }
        })
        .fail(function (xhr) {
            const message = (xhr.responseJSON && xhr.responseJSON.error)
                || "The connection was interrupted or the import failed. Some documents may already have been imported.";

            if (xhr.responseJSON && xhr.responseJSON.boxConnected === false) {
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

    setConnection(connected);
});