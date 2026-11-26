"""Helpers for tests. All data here is fictional."""
import io
import zipfile

from hubconnect.models import Person, Role
from sop import services
from sop.models import Section

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def make_person(eid="900100", first="Test", last="Person", rank="Firefighter", station="01", shift="A",
                division="Fire Suppression", admin=False, **extra):
    defaults = dict(first_name=first, last_name=last, rank=rank, station=station, shift=shift, division=division,
                    status="active", may_use_app=True, sign_in_locked=False)
    defaults.update(extra)
    person, _ = Person.objects.update_or_create(employee_id=eid, defaults=defaults)
    if admin:
        Role.objects.get_or_create(employee_id=eid, role=Role.ADMINISTRATOR)
    return person


def section(number=4):
    return Section.objects.get_or_create(number=number)[0]


def published_sop(admin, title="Sample Title", body=None, number_section=4, requires_signoff=False, due_date=None,
                  old_numbers=(), audience=None):
    sop = services.create_sop(admin, section(number_section), title, old_numbers=list(old_numbers))
    draft = sop.draft_version
    services.save_draft(admin, draft, title=title,
                        body=body or "<h2>Purpose</h2><p>Sample purpose text.</p><h2>Procedure</h2><p>Sample steps.</p>",
                        requires_signoff=requires_signoff, due_date=due_date, audience=audience)
    services.publish(admin, draft)
    sop.refresh_from_db()
    return sop


def revise_and_publish(admin, sop, body, note="Changed", requires_signoff=False, due_date=None):
    draft = services.start_revision(admin, sop)
    services.save_draft(admin, draft, title=sop.title, body=body, change_note=note,
                        requires_signoff=requires_signoff, due_date=due_date)
    services.publish(admin, draft)
    sop.refresh_from_db()
    return sop


def make_docx(paragraphs_xml, styles_xml="", numbering_xml=""):
    """Build a minimal .docx (zip) from the inner XML of word/document.xml's body."""
    document = (f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W_NS}" '
                f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body>'
                f'{paragraphs_xml}</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", document)
        if styles_xml:
            z.writestr("word/styles.xml", f'<?xml version="1.0"?><w:styles xmlns:w="{W_NS}">{styles_xml}</w:styles>')
        if numbering_xml:
            z.writestr("word/numbering.xml", f'<?xml version="1.0"?><w:numbering xmlns:w="{W_NS}">{numbering_xml}</w:numbering>')
    return buf.getvalue()


def para(text, style=None, bold=False, num=None):
    ppr = ""
    if style or num:
        ppr = "<w:pPr>"
        if style:
            ppr += f'<w:pStyle w:val="{style}"/>'
        if num:
            ppr += f'<w:numPr><w:ilvl w:val="{num[1]}"/><w:numId w:val="{num[0]}"/></w:numPr>'
        ppr += "</w:pPr>"
    rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return f"<w:p>{ppr}<w:r>{rpr}<w:t>{text}</w:t></w:r></w:p>"


STYLES = ('<w:style w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
          '<w:style w:styleId="Heading2"><w:name w:val="heading 2"/></w:style>'
          '<w:style w:styleId="Title"><w:name w:val="Title"/></w:style>')
NUMBERING = ('<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/></w:lvl></w:abstractNum>'
             '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/></w:lvl></w:abstractNum>'
             '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num><w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>')
