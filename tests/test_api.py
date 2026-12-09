import pytest
import psycopg2
from psycopg2.extras import Json


def insert_property(
    database,
    *,
    local_id,
    municipality,
    farm_number,
    property_number,
    point_wkt="POINT(10 60)",
    area_25833_wkt=None,
    area_center_wkt="POINT(10 60)",
    area_center_srid=4258,
    area_buffer_m=5,
    section_number=None,
    lease_number=None,
    object_type="Teig",
    main_area=True,
    shared_parcel=False,
    parcel_text=None,
):
    point_x, point_y = point_wkt.removeprefix("POINT(").removesuffix(")").split()
    point_json = {
        "representasjonspunkt_ost": float(point_x),
        "representasjonspunkt_nord": float(point_y),
        "koordsys": 4258,
    }

    connection = psycopg2.connect(**database)
    try:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO api_teig_anlegg (
                        objtype, gardsnummer, bruksnummer, festenummer,
                        seksjonsnummer, kommunenummer, hoved, lokalid,
                        representasjonspunkt, representasjonspunkt_json,
                        representasjonspunkt_geojson,
                        omrade_4258_curve_to_line, omrade_25833,
                        oppdateringsdato, matrikkelnummertekst,
                        teigmedflerematrikkelenheter, uregistrertjordsameie,
                        noyaktighetsklasseteig
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s,
                        ST_GeomFromText(%s, 4258), %s, %s,
                        ST_Transform(COALESCE(
                            ST_GeomFromText(%s, 25833),
                            ST_Buffer(ST_Transform(
                                ST_GeomFromText(%s, %s), 25833
                            ), %s)
                        ), 4258),
                        COALESCE(
                            ST_GeomFromText(%s, 25833),
                            ST_Buffer(ST_Transform(
                                ST_GeomFromText(%s, %s), 25833
                            ), %s)
                        ),
                        TIMESTAMP '2020-06-16 03:58:58',
                        %s, %s, FALSE, 'Gult'
                    )
                    """,
                    (
                        object_type,
                        farm_number,
                        property_number,
                        lease_number,
                        section_number,
                        municipality,
                        main_area,
                        local_id,
                        point_wkt,
                        Json(point_json),
                        Json({"type": "Point", "coordinates": [0, 0]}),
                        area_25833_wkt,
                        area_center_wkt,
                        area_center_srid,
                        area_buffer_m,
                        area_25833_wkt,
                        area_center_wkt,
                        area_center_srid,
                        area_buffer_m,
                        parcel_text or f"{farm_number}/{property_number}",
                        shared_parcel,
                    ),
                )
    finally:
        connection.close()


def insert_nonmatching_property(database, local_id):
    insert_property(
        database,
        local_id=local_id,
        municipality="9999",
        farm_number=999,
        property_number=999,
    )


def move_test_area(database, local_id, point_wkt, offset_m, buffer_m):
    with psycopg2.connect(**database) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE api_teig_anlegg
                SET omrade_4258_curve_to_line = ST_Transform(
                        ST_Buffer(ST_Translate(
                            ST_Transform(ST_GeomFromText(%s, 4258), 25833),
                            %s, 0
                        ), %s),
                        4258
                    ),
                    omrade_25833 = ST_Buffer(
                        ST_Translate(
                            ST_Transform(ST_GeomFromText(%s, 4258), 25833),
                            %s, 0
                        ), %s
                    )
                WHERE lokalid = %s
                """,
                (
                    point_wkt,
                    offset_m,
                    buffer_m,
                    point_wkt,
                    offset_m,
                    buffer_m,
                    local_id,
                ),
            )


def test_geokoding_returns_exact_property_and_excludes_near_match(
    client, test_database
):
    insert_property(
        test_database,
        local_id=1001,
        municipality="3413",
        farm_number=6,
        property_number=501,
        point_wkt="POINT(10 60)",
        area_25833_wkt="POLYGON((286770 6746476,286780 6746476,286780 6746486,286770 6746486,286770 6746476))",
    )
    insert_property(
        test_database,
        local_id=1002,
        municipality="3413",
        farm_number=6,
        property_number=502,
        point_wkt="POINT(10.1 60)",
        area_25833_wkt="POLYGON((286790 6746476,286800 6746476,286800 6746486,286790 6746486,286790 6746476))",
    )

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "3413-6/501"},
    )

    assert response.status_code == 200
    assert [
        feature["properties"]["lokalid"] for feature in response.json["features"]
    ] == [1001]


def test_point_search_returns_inside_radius_and_excludes_outside_property(
    client, test_database
):
    insert_property(
        test_database,
        local_id=2001,
        municipality="3413",
        farm_number=6,
        property_number=601,
        point_wkt="POINT(10 60)",
        area_25833_wkt="POLYGON((286908.27 6746480,286918.27 6746480,286918.27 6746490,286908.27 6746490,286908.27 6746480))",
    )
    insert_property(
        test_database,
        local_id=2002,
        municipality="3413",
        farm_number=6,
        property_number=602,
        point_wkt="POINT(10.1 60)",
        area_25833_wkt="POLYGON((286950.27 6746480,286960.27 6746480,286960.27 6746490,286950.27 6746490,286950.27 6746480))",
    )

    response = client.get(
        "/eiendom/v1/punkt",
        query_string={
            "nord": 6746481.09,
            "ost": 286775.27,
            "koordsys": 25833,
            "radius": 135,
        },
    )

    assert response.status_code == 200
    assert [
        (property_["lokalid"], property_["meterFraPunkt"])
        for property_ in response.json["eiendom"]
    ] == [(2001, 133)]


def test_geokoding_returns_all_parcels_for_a_property(client, test_database):
    for local_id, main_area in ((3001, True), (3002, False), (3003, False)):
        insert_property(
            test_database,
            local_id=local_id,
            municipality="3413",
            farm_number=339,
            property_number=42,
            main_area=main_area,
        )
    insert_nonmatching_property(test_database, 3004)

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "3413-339/42"},
    )

    assert response.status_code == 200
    features = response.json["features"]
    assert len(features) == 3
    assert all(feature["properties"]["objekttype"] == "Teig" for feature in features)


def test_matrikkelnummer_with_zero_festenummer_returns_section(client, test_database):
    insert_property(
        test_database,
        local_id=4001,
        municipality="3413",
        farm_number=6,
        property_number=501,
        section_number=2,
        parcel_text="6/501/0/2",
    )
    insert_property(
        test_database,
        local_id=4002,
        municipality="3413",
        farm_number=6,
        property_number=501,
        section_number=3,
    )

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "3413-6/501/0/2"},
    )

    assert response.status_code == 200
    properties = response.json["features"][0]["properties"]
    assert properties["festenummer"] is None
    assert properties["seksjonsnummer"] == 2
    assert properties["matrikkelnummertekst"] == "6/501/0/2"
    assert properties["lokalid"] == 4001


def insert_property_with_leaseholds(database):
    insert_property(
        database,
        local_id=4101,
        municipality="3413",
        farm_number=325,
        property_number=2,
        parcel_text="325/2",
    )
    insert_property(
        database,
        local_id=4102,
        municipality="3413",
        farm_number=325,
        property_number=2,
        lease_number=1,
        main_area=False,
        parcel_text="325/2/1",
    )
    insert_property(
        database,
        local_id=4103,
        municipality="3413",
        farm_number=325,
        property_number=2,
        lease_number=2,
        main_area=False,
        parcel_text="325/2/2",
    )


def test_matrikkelnummer_without_festenummer_returns_property_and_leaseholds(
    client, test_database
):
    insert_property_with_leaseholds(test_database)

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "3413-325/2"},
    )

    assert response.status_code == 200
    assert sorted(
        feature["properties"]["lokalid"] for feature in response.json["features"]
    ) == [4101, 4102, 4103]


def test_matrikkelnummer_with_festenummer_zero_excludes_leaseholds(
    client, test_database
):
    insert_property_with_leaseholds(test_database)

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "3413-325/2/0"},
    )

    assert response.status_code == 200
    assert [
        feature["properties"]["lokalid"] for feature in response.json["features"]
    ] == [4101]


def test_festenummer_zero_as_individual_field_excludes_leaseholds(
    client, test_database
):
    insert_property_with_leaseholds(test_database)

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={
            "kommunenummer": 3413,
            "gardsnummer": 325,
            "bruksnummer": 2,
            "festenummer": 0,
        },
    )

    assert response.status_code == 200
    assert [
        feature["properties"]["lokalid"] for feature in response.json["features"]
    ] == [4101]


def test_festenummer_zero_matches_both_null_and_zero_in_database(
    client, test_database
):
    insert_property(
        test_database,
        local_id=4201,
        municipality="3413",
        farm_number=326,
        property_number=3,
        lease_number=None,
        parcel_text="326/3",
    )
    insert_property(
        test_database,
        local_id=4202,
        municipality="3413",
        farm_number=326,
        property_number=3,
        lease_number=0,
        main_area=False,
        parcel_text="326/3",
    )
    insert_property(
        test_database,
        local_id=4203,
        municipality="3413",
        farm_number=326,
        property_number=3,
        lease_number=1,
        main_area=False,
        parcel_text="326/3/1",
    )

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "3413-326/3/0"},
    )

    assert response.status_code == 200
    assert sorted(
        feature["properties"]["lokalid"] for feature in response.json["features"]
    ) == [4201, 4202]


def test_matrikkelnummer_with_festenummer_one_returns_only_leasehold(
    client, test_database
):
    insert_property_with_leaseholds(test_database)

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "3413-325/2/1"},
    )

    assert response.status_code == 200
    assert [
        feature["properties"]["lokalid"] for feature in response.json["features"]
    ] == [4102]


def test_geokoding_can_return_area_geometry(client, test_database):
    insert_property(
        test_database,
        local_id=5001,
        municipality="3413",
        farm_number=6,
        property_number=518,
    )
    insert_nonmatching_property(test_database, 5002)

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "3413-6/518", "omrade": "true"},
    )

    assert response.status_code == 200
    geometry = response.json["features"][0]["geometry"]
    assert geometry["type"] == "Polygon"
    assert geometry["coordinates"]


@pytest.mark.parametrize(
    ("matrikkelnummer", "message"),
    [
        (
            r"3413-6/501\0/2",
            "Ugyldig(e) tegn i søkeparameteret. Husk på at matrikkelnummer bruker "
            "skråstreker /, og ikke bakstreker (omvendt skråstrek) \\.",
        ),
        (
            "3413-6",
            "Mangler skråstrek i matrikkelnummeret etter gardsnummeret.",
        ),
        (
            "/",
            "Feil i matrikkelnummeret, forventer en bindestrek mellom "
            "kommunenummer-gardsnummer",
        ),
    ],
)
def test_invalid_matrikkelnummer_is_rejected(client, matrikkelnummer, message):
    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": matrikkelnummer},
    )

    assert response.status_code == 400
    assert response.json["errors"]["message"] == message


def test_geokoding_returns_empty_collection_when_no_property_matches(
    client, test_database
):
    insert_property(
        test_database,
        local_id=6001,
        municipality="9999",
        farm_number=555,
        property_number=22,
    )

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "9999-555/23"},
    )

    assert response.status_code == 200
    assert response.json == {"type": "FeatureCollection", "features": []}


def test_point_search_returns_null_numbers_for_placeholder_matrikkelnummer(
    client, test_database
):
    # The database view stores placeholder numbers (0/1, 0/0) as NULL, so the
    # fixture does the same; this verifies the API returns them as null.
    insert_property(
        test_database,
        local_id=7001,
        municipality="1119",
        farm_number=None,
        property_number=None,
        section_number=None,
        parcel_text="0/1",
        point_wkt="POINT(5.84620469 58.51245)",
        area_center_wkt="POINT(5.84620469 58.51245)",
    )
    insert_nonmatching_property(test_database, 7002)

    response = client.get(
        "/eiendom/v1/punkt",
        query_string={
            "nord": 58.51245,
            "ost": 5.84620469,
            "koordsys": 4258,
            "radius": 10,
        },
    )

    assert response.status_code == 200
    assert len(response.json["eiendom"]) == 1
    property_ = response.json["eiendom"][0]
    assert property_["lokalid"] == 7001
    assert property_["meterFraPunkt"] == 0
    assert property_["kommunenummer"] == "1119"
    assert property_["gardsnummer"] is None
    assert property_["bruksnummer"] is None
    assert property_["festenummer"] is None
    assert property_["seksjonsnummer"] is None


def test_geokoding_accepts_individual_matrikkelnummer_fields(client, test_database):
    insert_property(
        test_database,
        local_id=8001,
        municipality="3413",
        farm_number=6,
        property_number=501,
        section_number=2,
        parcel_text="6/501/0/2",
    )
    insert_property(
        test_database,
        local_id=8002,
        municipality="3413",
        farm_number=6,
        property_number=502,
        section_number=2,
    )

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={
            "kommunenummer": 3413,
            "gardsnummer": 6,
            "bruksnummer": 501,
            "festenummer": 0,
            "seksjonsnummer": 2,
        },
    )

    assert response.status_code == 200
    assert response.json["features"][0]["properties"]["matrikkelnummertekst"] == (
        "6/501/0/2"
    )


def test_main_area_is_ordered_first(client, test_database):
    for local_id, main_area in ((9001, False), (9002, True), (9003, False)):
        insert_property(
            test_database,
            local_id=local_id,
            municipality="3454",
            farm_number=107,
            property_number=5,
            main_area=main_area,
        )
    insert_nonmatching_property(test_database, 9004)

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={
            "matrikkelnummer": "3454-107/5",
            "filtrer": "features.properties.hovedområde",
        },
    )

    assert response.status_code == 200
    properties = [
        feature["properties"] for feature in response.json["features"]
    ]
    assert [property_["hovedområde"] for property_ in properties] == [
        True,
        False,
        False,
    ]
    assert set(properties[0]) == {"hovedområde"}


def test_section_without_geometry_falls_back_to_parent_property(client, test_database):
    insert_property(
        test_database,
        local_id=10001,
        municipality="3413",
        farm_number=6,
        property_number=518,
        parcel_text="6/518",
    )
    insert_nonmatching_property(test_database, 10002)

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "3413-6/518/0/2"},
    )

    assert response.status_code == 200
    properties = response.json["features"][0]["properties"]
    assert properties["seksjonsnummer"] is None
    assert properties["matrikkelnummertekst"] == "6/518"
    assert properties["lokalid"] == 10001


def test_property_can_have_teig_and_anleggsprojeksjonsflate(client, test_database):
    for local_id, object_type in (
        (11001, "Teig"),
        (11002, "Anleggsprojeksjonsflate"),
    ):
        insert_property(
            test_database,
            local_id=local_id,
            municipality="0301",
            farm_number=377,
            property_number=4,
            object_type=object_type,
        )
    insert_nonmatching_property(test_database, 11003)

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={"matrikkelnummer": "0301-377/4"},
    )

    assert response.status_code == 200
    assert {
        feature["properties"]["objekttype"] for feature in response.json["features"]
    } == {"Teig", "Anleggsprojeksjonsflate"}


def test_point_search_returns_each_parcel_on_shared_teig(client, test_database):
    for local_id, property_number in ((12001, 1), (12002, 7)):
        insert_property(
            test_database,
            local_id=local_id,
            municipality="0001",
            farm_number=46,
            property_number=property_number,
            parcel_text="46/1,7",
            point_wkt="POINT(11 60)",
            area_center_wkt="POINT(11 60)",
            shared_parcel=True,
        )

    response = client.get(
        "/eiendom/v1/punkt",
        query_string={
            "nord": 60,
            "ost": 11,
            "koordsys": 4326,
            "radius": 1,
        },
    )

    assert response.status_code == 200
    properties = response.json["eiendom"]
    assert len(properties) == 2
    assert all(property_["meterFraPunkt"] == 0 for property_ in properties)
    assert all(
        property_["teigmedflerematrikkelenheter"] for property_ in properties
    )
    assert all(
        property_["matrikkelnummertekst"] == "46/1,7" for property_ in properties
    )


def test_point_area_search_returns_only_areas_within_radius(client, test_database):
    search_point = "POINT(10.723 59.928)"
    insert_property(
        test_database,
        local_id=13001,
        municipality="0301",
        farm_number=215,
        property_number=81,
        area_center_wkt=search_point,
        area_buffer_m=2,
    )
    insert_property(
        test_database,
        local_id=13002,
        municipality="0301",
        farm_number=215,
        property_number=61,
        area_center_wkt=search_point,
        area_buffer_m=2,
    )
    insert_property(
        test_database,
        local_id=13003,
        municipality="0301",
        farm_number=215,
        property_number=99,
        area_center_wkt=search_point,
        area_buffer_m=2,
    )
    move_test_area(test_database, 13002, search_point, offset_m=4, buffer_m=2)
    move_test_area(test_database, 13003, search_point, offset_m=20, buffer_m=2)

    response = client.get(
        "/eiendom/v1/punkt/omrader",
        query_string={
            "nord": 59.928,
            "ost": 10.723,
            "koordsys": 4258,
            "radius": 10,
        },
    )

    assert response.status_code == 200
    assert [
        (
            feature["properties"]["lokalid"],
            feature["properties"]["meterFraPunkt"],
            feature["properties"]["matrikkelnummertekst"],
        )
        for feature in response.json["features"]
    ] == [(13001, 0, "215/81"), (13002, 2, "215/61")]


def test_transformed_geojson_includes_requested_crs(client, test_database):
    insert_property(
        test_database,
        local_id=14001,
        municipality="3413",
        farm_number=6,
        property_number=501,
        section_number=2,
        parcel_text="6/501/0/2",
        point_wkt="POINT(11.11041 60.78311)",
    )
    insert_property(
        test_database,
        local_id=14002,
        municipality="3413",
        farm_number=6,
        property_number=502,
        section_number=2,
    )

    response = client.get(
        "/eiendom/v1/geokoding",
        query_string={
            "matrikkelnummer": "3413-6/501/0/2",
            "utkoordsys": 25833,
        },
    )

    assert response.status_code == 200
    assert response.json["crs"] == {
        "type": "name",
        "properties": {"name": "EPSG:25833"},
    }
    with psycopg2.connect(**test_database) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT ST_X(p), ST_Y(p) FROM (
                    SELECT ST_Transform(
                        ST_GeomFromText('POINT(11.11041 60.78311)', 4258), 25833
                    ) AS p
                ) AS transformed
                """
            )
            expected = cursor.fetchone()

    # The API rounds the GeoJSON output to 5 decimals.
    coordinates = response.json["features"][0]["geometry"]["coordinates"]
    assert coordinates == pytest.approx(expected, abs=1e-4)
