"""SVG uploads are judged as parsed XML, so other spellings of script and active content are rejected too."""

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from apps.cms.models.media import validate_asset_file_type

SVG = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'

UNSAFE = {
    "namespaced script": f'<svg {SVG} xmlns:s="http://www.w3.org/2000/svg"><s:script>alert(1)</s:script></svg>',
    "entity-encoded javascript href": f'<svg {SVG}><a xlink:href="jav&#x61;script:alert(1)"><text>x</text></a></svg>',
    "tab inside javascript href": f'<svg {SVG}><a href="java&#x09;script:alert(1)"><text>x</text></a></svg>',
    "vbscript href": f'<svg {SVG}><a href="vbscript:msgbox(1)"><text>x</text></a></svg>',
    "foreignObject iframe srcdoc": (
        f'<svg {SVG}><foreignObject width="9" height="9"><iframe xmlns="http://www.w3.org/1999/xhtml" '
        'srcdoc="&lt;script&gt;alert(1)&lt;/script&gt;"/></foreignObject></svg>'
    ),
    "xhtml script element": f'<svg {SVG}><h:script xmlns:h="http://www.w3.org/1999/xhtml">alert(1)</h:script></svg>',
    "unknown-namespace element": f'<svg {SVG}><x:widget xmlns:x="urn:example:widgets"/></svg>',
    "event handler": f'<svg {SVG}><rect width="1" height="1" onmouseover="alert(1)"/></svg>',
    "namespaced event handler": f'<svg {SVG} xmlns:e="urn:example"><rect e:onclick="alert(1)"/></svg>',
    "attlist default handler": (
        f"<!DOCTYPE svg [<!ATTLIST svg onload CDATA \"alert(1)\">]><svg {SVG}><rect width='1' height='1'/></svg>"
    ),
    "entity declaration": f'<!DOCTYPE svg [<!ENTITY js "javascript:alert(1)">]><svg {SVG}><a href="&js;"/></svg>',
    "xml-stylesheet instruction": (
        f'<?xml version="1.0"?><?xml-stylesheet type="text/xsl" href="evil.xsl"?><svg {SVG}></svg>'
    ),
    "animated href": f'<svg {SVG}><a><animate attributeName="href" values="#a;https://example.org"/></a></svg>',
    "set xlink:href": f'<svg {SVG}><a><set attributeName="xlink:href" to="#b"/></a></svg>',
    "data url in use": f'<svg {SVG}><use href="data:image/svg+xml;base64,PHN2Zz4="/></svg>',
    "data url link": f'<svg {SVG}><a href="data:text/html,hello"><text>x</text></a></svg>',
    "svg data url image": f'<svg {SVG}><image href="data:image/svg+xml,&lt;svg/&gt;"/></svg>',
    "root outside the svg namespace": '<svg><rect width="1" height="1"/></svg>',
    "xhtml document": '<html xmlns="http://www.w3.org/1999/xhtml"><body>svg</body></html>',
}

SAFE = {
    "plain icon": f'<svg {SVG} viewBox="0 0 24 24"><path d="M0 0h24v24H0z" fill="none"/><circle r="4"/></svg>',
    "illustrator export": (
        '<?xml version="1.0" encoding="utf-8"?>\n<!-- Generator: Example Editor -->\n'
        '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">\n'
        f"<svg {SVG}><title>Logo</title><style>.st0{{fill:#002856}}</style><g><path class='st0' d='M0 0h9'/></g>"
        "</svg>"
    ),
    "inkscape metadata": (
        f'<svg {SVG} xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
        'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:cc="http://creativecommons.org/ns#" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" inkscape:version="1.3">'
        '<sodipodi:namedview id="nv" inkscape:zoom="1"/><metadata><rdf:RDF><cc:Work rdf:about="">'
        "<dc:format>image/svg+xml</dc:format></cc:Work></rdf:RDF></metadata><rect width='2' height='2'/></svg>"
    ),
    "embedded raster images": (
        f'<svg {SVG}><image href="data:image/png;base64,iVBORw0KGgo="/>'
        '<image xlink:href="data:image/jpeg;base64,/9j/4AAQ"/></svg>'
    ),
    "links and animations": (
        f'<svg {SVG}><a xlink:href="https://example.org/about?q=data:1"><text>About</text></a>'
        '<rect><animate attributeName="opacity" values="0;1;0" dur="2s"/></rect>'
        '<filter id="f"><feColorMatrix type="matrix" values="1 0 0 0 0 0 1 0 0 0 0 0 1 0 0 0 0 0 1 0"/></filter>'
        "</svg>"
    ),
    "data-onload attribute": f'<svg {SVG} data-onload="label"></svg>',
}


def _upload(markup, encoding="utf-8"):
    return SimpleUploadedFile("asset.svg", markup.encode(encoding), content_type="image/svg+xml")


class SvgAssetSafetyTests(SimpleTestCase):
    def test_rejects_active_content_in_any_spelling(self):
        for label, markup in UNSAFE.items():
            with self.subTest(label), self.assertRaises(ValidationError):
                validate_asset_file_type(_upload(markup))

    def test_rejects_script_in_a_utf16_file(self):
        with self.assertRaises(ValidationError):
            validate_asset_file_type(_upload(f"<svg {SVG}><script>alert(1)</script></svg>", "utf-16"))

    def test_rejects_markup_that_is_not_xml(self):
        for markup in ("this is just plain text", f"<svg {SVG}><rect></svg>"):
            with self.subTest(markup), self.assertRaises(ValidationError):
                validate_asset_file_type(_upload(markup))

    def test_accepts_ordinary_svg_files(self):
        for label, markup in SAFE.items():
            with self.subTest(label):
                validate_asset_file_type(_upload(markup))

    def test_rejection_names_the_reason(self):
        with self.assertRaisesMessage(ValidationError, "<script> element"):
            validate_asset_file_type(_upload(UNSAFE["namespaced script"]))
