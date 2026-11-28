# MusicXML XSD

Vendored from the W3C Music Notation Community Group repository:

- source: https://github.com/w3c/musicxml/tree/gh-pages/schema
- schema: MusicXML 4.1 (draft) XSD

Files:

- `musicxml.xsd` — the MusicXML schema.
- `xml.xsd` and `xlink.xsd` — imported W3C schemas.

The only local modification is in `musicxml.xsd`: the two `xs:import`
`schemaLocation` values were changed from absolute `http://www.musicxml.org/xsd/...`
URLs to the local filenames, so validation works offline. Keep the three files
together when regenerating or upgrading the schema.
