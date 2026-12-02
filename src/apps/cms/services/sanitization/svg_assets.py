"""Upload-time safety check for SVG assets.

An SVG opened directly (``image/svg+xml``) is a document that runs its scripts on the media origin, so an
upload is rejected, never cleaned, when anything in it could run script or pull in active content. The
file is parsed (defusedxml), so prefixed (``<s:script>``) and entity-encoded (``jav&#x61;script:``)
spellings are judged exactly as a browser's XML parser sees them, whatever the file's encoding.
"""

from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import DefusedXMLParser

SVG_NS = "http://www.w3.org/2000/svg"
# Editor metadata that browsers build as inert generic elements (Inkscape, Illustrator, RDF/CC/DC, Sketch).
INERT_METADATA_NAMESPACES = frozenset(
    {
        "http://www.inkscape.org/namespaces/inkscape",
        "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd",
        "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
        "http://creativecommons.org/ns#",
        "http://web.resource.org/cc/",
        "http://purl.org/dc/elements/1.1/",
        "http://purl.org/dc/terms/",
        "http://ns.adobe.com/AdobeIllustrator/10.0/",
        "adobe:ns:meta/",
        "http://www.bohemiancoding.com/sketch/ns",
    }
)
_BLOCKED_SVG_ELEMENTS = frozenset({"script", "foreignobject", "iframe", "embed", "object", "handler", "listener"})
_ANIMATION_ELEMENTS = frozenset({"animate", "animatecolor", "animatemotion", "animatetransform", "set"})
_URL_ATTRIBUTES = frozenset({"href", "src", "values", "to", "from", "by"})
_RASTER_IMAGE_ELEMENTS = frozenset({"image", "feimage"})
_RASTER_DATA_PREFIXES = tuple(
    f"data:image/{kind}{sep}" for kind in ("png", "jpeg", "jpg", "gif", "webp") for sep in ";,"
)
_SCRIPT_SCHEMES = ("javascript:", "vbscript:")


class _Rejected(Exception):
    pass


def _split(name: str) -> tuple[str, str]:
    if name.startswith("{"):
        namespace, _, local = name[1:].partition("}")
        return namespace, local
    return "", name


def _url_text(value: str) -> str:
    """The value as a browser's URL parser reads it: whitespace and control characters gone, lower-cased."""
    return "".join(ch for ch in value if ch > " " and ch != "\x7f").lower()


class _SvgAudit:
    """XMLParser target that raises ``_Rejected`` at the first construct that could run script."""

    def __init__(self):
        self.root_seen = False

    def on_doctype(self, name, sysid, pubid, has_internal_subset):
        if has_internal_subset:
            raise _Rejected("it declares a DTD internal subset (<!ENTITY>/<!ATTLIST>)")

    def pi(self, target, data):
        if target.strip().lower() == "xml-stylesheet":
            raise _Rejected("it loads a stylesheet through an xml-stylesheet processing instruction")

    def start(self, tag, attrib):
        namespace, local = _split(tag)
        if not self.root_seen:
            self.root_seen = True
            if (namespace, local) != (SVG_NS, "svg"):
                raise _Rejected(f'its root element must be <svg xmlns="{SVG_NS}">')
        if namespace == SVG_NS:
            if local.lower() in _BLOCKED_SVG_ELEMENTS:
                raise _Rejected(f"it contains a <{local}> element")
        elif namespace not in INERT_METADATA_NAMESPACES:
            raise _Rejected(f"it contains an element outside the SVG namespace (<{local}>)")
        for key, value in attrib.items():
            self._check_attribute(local.lower(), _split(key)[1].lower(), value)

    @staticmethod
    def _check_attribute(element, name, value):
        if name.startswith("on"):
            raise _Rejected(f"it contains an event handler attribute ({name})")
        url = _url_text(value)
        if any(scheme in url for scheme in _SCRIPT_SCHEMES):
            raise _Rejected("it contains a javascript: or vbscript: URL")
        # values/to/from/by hold ";"-separated lists, so every item is a URL start.
        if name in _URL_ATTRIBUTES and any(item.startswith("data:") for item in url.split(";")):
            raster = element in _RASTER_IMAGE_ELEMENTS and name == "href" and url.startswith(_RASTER_DATA_PREFIXES)
            if not raster:
                raise _Rejected("it contains a data: URL other than an embedded PNG, JPEG, GIF or WebP image")
        if (
            element in _ANIMATION_ELEMENTS
            and name == "attributename"
            and (url.endswith("href") or url.startswith("on"))
        ):
            raise _Rejected(f"it animates the {value.strip()} attribute")

    def end(self, tag):
        pass

    def data(self, data):
        pass

    def close(self):
        return None


def find_svg_hazard(content: bytes) -> str | None:
    """Return why an uploaded SVG must be rejected, or None when it is safe to serve as a document."""
    audit = _SvgAudit()
    parser = DefusedXMLParser(target=audit, forbid_dtd=False, forbid_entities=True, forbid_external=True)
    parser.parser.StartDoctypeDeclHandler = audit.on_doctype
    try:
        parser.feed(content)
        parser.close()
    except _Rejected as exc:
        return f"SVG was rejected as unsafe: {exc}."
    except DefusedXmlException:
        return "SVG was rejected as unsafe: it declares XML entities or external references."
    except ParseError:
        return "SVG file content is invalid."
    return None
