import uuid

import psycopg2
import pytest
from testcontainers.postgres import PostgresContainer

import config
from app import app


POSTGIS_IMAGE = "postgis/postgis:16-3.4"
POSTGRES_USER = "test"
POSTGRES_PASSWORD = "test"
POSTGRES_DATABASE = "test"


@pytest.fixture(scope="session")
def postgres_container():
    with PostgresContainer(
        POSTGIS_IMAGE,
        username=POSTGRES_USER,
        password=POSTGRES_PASSWORD,
        dbname=POSTGRES_DATABASE,
    ) as container:
        yield container


@pytest.fixture
def test_database(postgres_container):
    host = postgres_container.get_container_host_ip()
    port = postgres_container.get_exposed_port(5432)
    database_name = f"test_{uuid.uuid4().hex}"
    connection_args = {
        "host": host,
        "port": port,
        "user": POSTGRES_USER,
        "password": POSTGRES_PASSWORD,
    }

    admin_connection = psycopg2.connect(
        dbname=POSTGRES_DATABASE,
        **connection_args,
    )
    try:
        admin_connection.autocommit = True
        with admin_connection.cursor() as cursor:
            cursor.execute(f'CREATE DATABASE "{database_name}"')
    finally:
        admin_connection.close()

    database_args = {**connection_args, "dbname": database_name}
    try:
        connection = psycopg2.connect(**database_args)
        try:
            with connection, connection.cursor() as cursor:
                cursor.execute("CREATE EXTENSION postgis")
                cursor.execute(
                    """
                    CREATE TABLE api_teig_anlegg (
                        objtype text NOT NULL,
                        gardsnummer integer,
                        bruksnummer integer,
                        festenummer integer,
                        seksjonsnummer integer,
                        kommunenummer varchar(4) NOT NULL,
                        hoved boolean NOT NULL,
                        lokalid integer PRIMARY KEY,
                        representasjonspunkt geometry(Point, 4258) NOT NULL,
                        representasjonspunkt_json jsonb NOT NULL,
                        representasjonspunkt_geojson jsonb,
                        omrade_4258_curve_to_line geometry(Geometry, 4258) NOT NULL,
                        omrade_25833 geometry(Geometry, 25833) NOT NULL,
                        oppdateringsdato timestamp NOT NULL,
                        matrikkelnummertekst text NOT NULL,
                        teigmedflerematrikkelenheter boolean NOT NULL,
                        uregistrertjordsameie boolean NOT NULL,
                        noyaktighetsklasseteig text
                    )
                    """
                )
        finally:
            connection.close()

        yield database_args
    finally:
        cleanup_connection = psycopg2.connect(
            dbname=POSTGRES_DATABASE,
            **connection_args,
        )
        try:
            cleanup_connection.autocommit = True
            with cleanup_connection.cursor() as cursor:
                cursor.execute(
                    f'DROP DATABASE IF EXISTS "{database_name}" WITH (FORCE)'
                )
        finally:
            cleanup_connection.close()


@pytest.fixture
def client(test_database, monkeypatch):
    database_uri = (
        f"postgresql://{test_database['host']}:{test_database['port']}"
        f"/{test_database['dbname']}"
    )
    monkeypatch.setattr(config, "db_uri", database_uri)
    monkeypatch.setattr(config, "db_user", POSTGRES_USER)
    monkeypatch.setattr(config, "db_password", POSTGRES_PASSWORD)

    app.config["TESTING"] = True
    return app.test_client()
