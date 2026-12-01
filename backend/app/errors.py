"""Uniform JSON errors: {"error": {"code": ..., "message": ..., "details": ...}}."""

from __future__ import annotations

import logging

import mysql.connector
from flask import Flask, jsonify
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException

log = logging.getLogger(__name__)

# MySQL error numbers that carry a business-rule message the client should see
SIGNAL = 1644                    # SQLSTATE 45000 raised by our triggers / procedures
DUP = 1062
FK_CHILD = 1452
FK_PARENT = 1451
CHECK = 3819


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details=None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"{what} not found")


def _body(code: str, message: str, details=None):
    err = {"code": code, "message": message}
    if details is not None:
        err["details"] = details
    return {"error": err}


def from_mysql(exc: mysql.connector.Error) -> ApiError:
    """Translate database rule violations into client errors; anything else is a server error."""
    if exc.errno == SIGNAL:
        return ApiError(409, "rule_violation", exc.msg)
    if exc.errno == DUP:
        return ApiError(409, "duplicate", "A record with the same key already exists")
    if exc.errno == FK_CHILD:
        return ApiError(422, "invalid_reference", "A referenced record does not exist")
    if exc.errno == FK_PARENT:
        return ApiError(409, "in_use", "The record is referenced by other data (for example, trips already operated)")
    if exc.errno == CHECK:
        return ApiError(422, "constraint_violation", "The values violate a database constraint")
    return ApiError(500, "database_error", "Database error")


def register(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def _api(e: ApiError):
        return jsonify(_body(e.code, e.message, e.details)), e.status

    @app.errorhandler(ValidationError)
    def _validation(e: ValidationError):
        details = [{"field": ".".join(str(p) for p in err["loc"]), "message": err["msg"]} for err in e.errors()]
        return jsonify(_body("validation_error", "Invalid request", details)), 422

    @app.errorhandler(mysql.connector.Error)
    def _mysql(e: mysql.connector.Error):
        api = from_mysql(e)
        if api.status >= 500:
            log.exception("database error")
        return jsonify(_body(api.code, api.message)), api.status

    @app.errorhandler(HTTPException)
    def _http(e: HTTPException):
        return jsonify(_body(e.name.lower().replace(" ", "_"), e.description)), e.code

    @app.errorhandler(Exception)
    def _other(e: Exception):
        log.exception("unhandled error")
        return jsonify(_body("server_error", "Internal server error")), 500
