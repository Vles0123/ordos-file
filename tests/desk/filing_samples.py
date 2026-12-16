"""In-memory office-style fixtures for the browser's local filing suggestions."""
from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def create_samples(folder: Path) -> None:
    """Place fresh fixtures only in the launcher-owned ephemeral directory."""
    # Word may split one contract number between two consecutive text runs.
    with ZipFile(folder / "sample.docx", "w", compression=ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="xml" ContentType="application/xml"/>
 <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>""")
        package.writestr("_rels/.rels", """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Id="document" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>""")
        package.writestr("word/document.xml", """<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
 <w:body>
  <w:p><w:r><w:t>收货清点报告</w:t></w:r></w:p>
  <w:p><w:r><w:t>合同编号</w:t></w:r><w:r><w:t>YC-2025-</w:t></w:r><w:r><w:t>018</w:t></w:r></w:p>
  <w:p><w:r><w:t>请对照仓库清点记录。</w:t></w:r></w:p>
 </w:body>
</w:document>""")

    # The existing demo PDF includes names as well. Use this as a second control
    # where the contract number is the only piece of identifying information.
    doc = PdfWriter()
    page = doc.add_blank_page(width=460, height=560)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 16 Tf 48 470 Td (Contract YC-2025-018) Tj ET\n")
    page.replace_contents(content)
    with (folder / "sample.pdf").open("wb") as stream:
        doc.write(stream)
    doc.close()
