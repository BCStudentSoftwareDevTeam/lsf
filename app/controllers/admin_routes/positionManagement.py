from flask import g, jsonify, render_template, request

from app.controllers.admin_routes import admin
from app.logic import boxPositionManager


@admin.route("/positions/import", methods=["GET"])
def positionImportPage():
    context = boxPositionManager.getPositionImportPageContext(g.currentUser)
    return render_template("admin/positionimport.html", **context)


@admin.route("/positions/import/connection", methods=["POST"])
def checkBoxConnection():
    result, statusCode = boxPositionManager.checkBoxConnection(
        g.currentUser, request.get_json(silent=True)
    )
    return jsonify(result), statusCode


@admin.route("/positions/import", methods=["POST"])
def importPositions():
    result, statusCode = boxPositionManager.importPositions(
        g.currentUser, request.get_json(silent=True)
    )
    return jsonify(result), statusCode