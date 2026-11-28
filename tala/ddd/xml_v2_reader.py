from dataclasses import dataclass, field
from types import MappingProxyType
from xml.parsers import expat

from tala.ddd.xml_v2_model import SourceElement, SourceLocation


class UnsupportedXmlError(Exception):
    def __init__(self, location):
        super().__init__("DTD and entity definitions are not supported")
        self.location = location


@dataclass
class _OpenElement:
    name: str
    attributes: dict[str, str]
    location: SourceLocation
    children: list[SourceElement] = field(default_factory=list)
    text_parts: list[str] = field(default_factory=list)


class _TreeBuilder:
    def __init__(self, parser, source_path):
        self._parser = parser
        self._source_path = source_path
        self._stack = []
        self.root = None

    def start_element(self, name, attributes):
        location = SourceLocation(
            self._source_path, self._parser.CurrentLineNumber, self._parser.CurrentColumnNumber + 1
        )
        self._stack.append(_OpenElement(name, attributes, location))

    def end_element(self, _name):
        opened = self._stack.pop()
        element = SourceElement(
            opened.name, MappingProxyType(opened.attributes), tuple(opened.children), "".join(opened.text_parts),
            opened.location
        )
        if self._stack:
            self._stack[-1].children.append(element)
        else:
            self.root = element

    def character_data(self, text):
        if self._stack:
            self._stack[-1].text_parts.append(text)

    def reject_doctype(self, _name, _system_id, _public_id, _has_internal_subset):
        location = SourceLocation(
            self._source_path, self._parser.CurrentLineNumber, self._parser.CurrentColumnNumber + 1
        )
        raise UnsupportedXmlError(location)


def read_xml_source(source, source_path):
    parser = expat.ParserCreate()
    builder = _TreeBuilder(parser, source_path)
    parser.StartElementHandler = builder.start_element
    parser.EndElementHandler = builder.end_element
    parser.CharacterDataHandler = builder.character_data
    parser.StartDoctypeDeclHandler = builder.reject_doctype
    parser.Parse(source, True)
    return builder.root
