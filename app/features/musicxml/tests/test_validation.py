"""MusicXML validation and temp-upload pipeline tests."""

import io

import pytest

from app.features.musicxml.services import MusicXMLValidator

VALID_MUSICXML = """<?xml version="1.0" encoding="utf-8"?>
<score-partwise version="4.0">
  <work><work-title>Test Work</work-title></work>
  <movement-title>Test Movement</movement-title>
  <identification><creator type="composer">Jane Doe</creator></identification>
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>1</divisions></attributes>
      <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
    </measure>
  </part>
</score-partwise>
"""


@pytest.mark.unit
def test_valid_musicxml_has_no_validation_errors(tmp_path):
    score = tmp_path / "score.musicxml"
    score.write_text(VALID_MUSICXML)
    assert MusicXMLValidator()(score) == []


@pytest.mark.unit
def test_malformed_xml_is_reported(tmp_path):
    score = tmp_path / "broken.musicxml"
    score.write_text("<score-partwise>")
    errors = MusicXMLValidator()(score)
    assert errors and "not well-formed" in errors[0]


@pytest.mark.unit
def test_schema_invalid_musicxml_is_reported(tmp_path):
    score = tmp_path / "wrong.musicxml"
    score.write_text('<score-partwise version="4.0"><part-list/></score-partwise>')
    errors = MusicXMLValidator()(score)
    assert errors and "does not conform to the schema" in errors[0]


@pytest.mark.unit
def test_external_entity_is_rejected_without_leaking_its_content(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET")
    score = tmp_path / "xxe.musicxml"
    score.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE score-partwise [<!ENTITY xxe SYSTEM "file://' + str(secret) + '">]>\n'
        '<score-partwise version="4.0"><movement-title>&xxe;</movement-title></score-partwise>'
    )
    errors = MusicXMLValidator()(score)
    assert errors
    assert "TOPSECRET" not in " ".join(errors)


def _signup(test_client):
    response = test_client.post(
        "/signup/",
        data={"email": "musicxml@example.com", "password": "secret", "name": "Mia", "surname": "Music"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)


def _upload(test_client, filename, content, dataset_type="musicxml"):
    return test_client.post(
        "/dataset/file/upload",
        data={"dataset_type": dataset_type, "file": (io.BytesIO(content.encode()), filename)},
        content_type="multipart/form-data",
    )


@pytest.mark.integration
def test_temp_upload_accepts_valid_musicxml(test_client):
    _signup(test_client)
    response = _upload(test_client, "score.musicxml", VALID_MUSICXML)
    assert response.status_code == 200
    filename = response.get_json()["filename"]
    assert filename.startswith("score") and filename.endswith(".musicxml")


@pytest.mark.integration
def test_temp_upload_rejects_mxml_extension(test_client):
    _signup(test_client)
    response = _upload(test_client, "score.mxml", VALID_MUSICXML)
    assert response.status_code == 400
    assert response.get_json()["message"] == "No valid file"


@pytest.mark.integration
def test_temp_upload_rejects_schema_invalid_musicxml(test_client):
    _signup(test_client)
    response = _upload(test_client, "wrong.musicxml", '<score-partwise version="4.0"><part-list/></score-partwise>')
    assert response.status_code == 400
    assert "does not conform" in response.get_json()["message"]
