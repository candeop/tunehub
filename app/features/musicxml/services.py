"""MusicXML validation, metadata extraction and preview helpers."""

from pathlib import Path

from lxml import etree

SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"
_SCHEMA: etree.XMLSchema | None = None


def _safe_parser() -> etree.XMLParser:
    """Parser hardened against XXE, external DTDs and network entity fetches."""
    return etree.XMLParser(
        no_network=True,
        resolve_entities=False,
        load_dtd=False,
        huge_tree=False,
    )


def get_schema() -> etree.XMLSchema:
    global _SCHEMA
    if _SCHEMA is None:
        schema_doc = etree.parse(str(SCHEMA_DIR / "musicxml.xsd"), _safe_parser())
        _SCHEMA = etree.XMLSchema(schema_doc)
    return _SCHEMA


def extract_musicxml_metadata(file_path: str | Path) -> dict:
    """Extract the descriptive metadata we can infer from a MusicXML score.

    The returned payload is stored in ``ItemMetaData.musicxml_metadata``. The
    generic fields (``title``, ``description``, ``authors``) are only used as
    defaults by the upload flow; values typed by the user win.
    """
    document = etree.parse(str(file_path), _safe_parser())

    def first_text(xpath: str) -> str | None:
        nodes = document.xpath(xpath)
        return nodes[0].strip() if nodes else None

    work_title = first_text("//work/work-title/text()")
    movement_title = first_text("//movement-title/text()")
    composers = [value.strip() for value in document.xpath('//identification/creator[@type="composer"]/text()')]
    parts = [value.strip() for value in document.xpath("//part-list/score-part/part-name/text()")]

    title = movement_title or work_title
    description = title or "MusicXML score"
    if parts:
        description = f"{description} for {', '.join(parts)}"

    return {
        "title": title,
        "description": description,
        "work_title": work_title,
        "movement_title": movement_title,
        "composers": composers,
        "parts": parts,
        "rights": first_text("//identification/rights/text()"),
        "software": first_text("//encoding/software/text()"),
        "version": document.getroot().get("version"),
    }


class MusicXMLValidator:
    """Callable adapter used by the dataset upload flow.

    Returns a list of validation errors; an empty list means the file is both
    well-formed XML and a valid MusicXML document.
    """

    def __call__(self, file_path: str | Path) -> list[str]:
        try:
            document = etree.parse(str(file_path), _safe_parser())
        except etree.XMLSyntaxError as exc:
            return [f"The MusicXML is not well-formed: {exc}"]

        schema = get_schema()
        try:
            valid = schema.validate(document)
        except etree.XMLSchemaValidateError as exc:
            # Unresolved entity references (e.g. a DTD/XXE attempt) can make
            # libxml2's validator fail internally instead of reporting a
            # normal schema error. Treat that as a validation failure.
            return [f"The MusicXML cannot be validated safely: {exc}"]
        if valid:
            return []
        return [
            f"The MusicXML does not conform to the schema: {error.message}"
            for error in schema.error_log
        ]
