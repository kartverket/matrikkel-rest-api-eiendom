from unittest.mock import MagicMock

import psycopg2
import pytest
from werkzeug.exceptions import InternalServerError

from app import database


@pytest.fixture
def connect(monkeypatch):
    mock = MagicMock()
    monkeypatch.setattr(database.psycopg2, "connect", mock)
    monkeypatch.setattr(database.time, "sleep", lambda _: None)
    return mock


def test_retries_transient_failure_until_connected(connect):
    connection = MagicMock()
    connect.side_effect = [
        psycopg2.OperationalError("server closed the connection unexpectedly"),
        psycopg2.OperationalError("server closed the connection unexpectedly"),
        connection,
    ]

    assert database.DbConn().conn is connection
    assert connect.call_count == 3


def test_gives_up_after_all_attempts_fail(connect):
    connect.side_effect = psycopg2.OperationalError("connection refused")

    with pytest.raises(InternalServerError) as error:
        database.DbConn()

    assert "Noe gikk galt" in error.value.description
    assert connect.call_count == 3


def test_single_attempt_when_retries_is_one(connect):
    connect.side_effect = psycopg2.OperationalError("connection refused")

    with pytest.raises(InternalServerError):
        database.DbConn(retries=1)

    assert connect.call_count == 1


@pytest.mark.parametrize(
    "exhaustion_error",
    [
        psycopg2.OperationalError("FATAL:  sorry, too many clients already"),
        psycopg2.OperationalError(
            "FATAL:  remaining connection slots are reserved for roles with the SUPERUSER attribute"
        ),
        psycopg2.OperationalError('FATAL:  too many connections for role "api"'),
        psycopg2.errors.TooManyConnections("some other message"),
    ],
)
def test_connection_exhaustion_is_not_retried(connect, exhaustion_error):
    connect.side_effect = exhaustion_error

    with pytest.raises(InternalServerError) as error:
        database.DbConn()

    assert "for mange tilkoblinger" in error.value.description
    assert connect.call_count == 1
