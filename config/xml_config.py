import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

from config.errors import AgenticConfigError
from config.push import get_push_setting
from config.validator import validate_config


_XML_ENCODING = re.compile(
    r"""<\?xml[^>]*\bencoding\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)


def _single_child(
    parent: ET.Element,
    tag: str,
    source: str,
    required: bool = False,
) -> Optional[ET.Element]:
    matches = parent.findall(tag)
    if len(matches) > 1:
        raise AgenticConfigError(
            f"XML configuration {source!r} contains multiple <{tag}> elements."
        )
    if not matches:
        if required:
            raise AgenticConfigError(
                f"XML configuration {source!r} is missing <{tag}>."
            )
        return None
    return matches[0]


def _text(element: ET.Element, tag: str, source: str) -> str:
    if len(element):
        raise AgenticConfigError(
            f"XML configuration {source!r} <{tag}> cannot contain child elements."
        )
    value = (element.text or "").strip()
    if not value:
        raise AgenticConfigError(
            f"XML configuration {source!r} requires a non-empty <{tag}> value."
        )
    return value


def _parse_agents(
    element: ET.Element,
    source: str,
) -> List[Dict[str, str]]:
    if element.attrib:
        raise AgenticConfigError(
            f"XML configuration {source!r} <agents> cannot have attributes."
        )
    agents = []
    for child in element:
        if child.tag != "agent":
            raise AgenticConfigError(
                f"XML configuration {source!r} only allows <agent> "
                "inside <agents>."
            )
        if len(child):
            raise AgenticConfigError(
                f"XML configuration {source!r} <agent> elements cannot contain "
                "child elements."
            )
        if set(child.attrib) != {"provider"}:
            raise AgenticConfigError(
                f"XML configuration {source!r} each <agent> must have only "
                "a provider attribute."
            )
        name = _text(child, "agent", source)
        provider = child.attrib.get("provider", "").strip()
        if not provider:
            raise AgenticConfigError(
                f"XML configuration {source!r} requires a provider attribute "
                "on each <agent>."
            )
        agents.append({"name": name, "provider": provider})
    return agents


def parse_xml(contents: bytes, source: str) -> Dict[str, Any]:
    try:
        text = contents.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AgenticConfigError(
            f"XML configuration {source!r} must be UTF-8 encoded."
        ) from exc

    declaration = _XML_ENCODING.search(text[:256])
    if declaration and declaration.group(1).lower().replace("-", "") != "utf8":
        raise AgenticConfigError(
            f"XML configuration {source!r} must declare UTF-8 encoding."
        )
    upper_text = text.upper()
    if "<!DOCTYPE" in upper_text or "<!ENTITY" in upper_text:
        raise AgenticConfigError(
            f"XML configuration {source!r} cannot contain DTD or entity declarations."
        )

    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise AgenticConfigError(
            f"Invalid XML in {source!r}: {exc}"
        ) from exc

    if root.tag != "agentic":
        raise AgenticConfigError(
            f"XML configuration {source!r} must have an <agentic> root element."
        )
    if root.attrib:
        raise AgenticConfigError(
            f"XML configuration {source!r} <agentic> cannot have attributes."
        )

    allowed_root_tags = {"db-name", "server-name", "defaults", "push"}
    for child in root:
        if child.tag not in allowed_root_tags:
            raise AgenticConfigError(
                f"XML configuration {source!r} has unsupported "
                f"<{child.tag}> under <agentic>."
            )

    database_element = _single_child(root, "db-name", source, required=True)
    server_element = _single_child(root, "server-name", source, required=True)
    if database_element is None or server_element is None:
        raise AgenticConfigError(
            f"XML configuration {source!r} requires <db-name> and <server-name>."
        )
    if database_element.attrib or server_element.attrib:
        raise AgenticConfigError(
            f"XML configuration {source!r} <db-name> and <server-name> "
            "cannot have attributes."
        )
    database_name = _text(database_element, "db-name", source)
    server_name = _text(server_element, "server-name", source)

    agentic: Dict[str, Any] = {
        "db-name": database_name,
        "server-name": server_name,
    }

    defaults_element = _single_child(root, "defaults", source)
    if defaults_element is not None:
        if defaults_element.attrib or (defaults_element.text or "").strip():
            raise AgenticConfigError(
                f"XML configuration {source!r} <defaults> cannot have "
                "attributes or text."
            )
        defaults: Dict[str, Any] = {}
        agentic["defaults"] = defaults
        allowed_default_tags = {"port", "debug", "agents"}
        for child in defaults_element:
            if child.tag not in allowed_default_tags:
                raise AgenticConfigError(
                    f"XML configuration {source!r} has unsupported "
                    f"<{child.tag}> under <defaults>."
                )

        port_element = _single_child(defaults_element, "port", source)
        if port_element is not None:
            if port_element.attrib:
                raise AgenticConfigError(
                    f"XML configuration {source!r} <port> cannot have attributes."
                )
            port_text = _text(port_element, "port", source)
            try:
                defaults["port"] = int(port_text)
            except ValueError as exc:
                raise AgenticConfigError(
                    f"XML configuration {source!r} <port> must be an integer."
                ) from exc

        debug_element = _single_child(defaults_element, "debug", source)
        if debug_element is not None:
            if debug_element.attrib:
                raise AgenticConfigError(
                    f"XML configuration {source!r} <debug> cannot have attributes."
                )
            debug_text = _text(debug_element, "debug", source).lower()
            if debug_text not in ("true", "false"):
                raise AgenticConfigError(
                    f"XML configuration {source!r} <debug> must be true or false."
                )
            defaults["debug"] = debug_text == "true"

        agents_element = _single_child(defaults_element, "agents", source)
        if agents_element is not None:
            defaults["agents"] = _parse_agents(agents_element, source)

    push_element = _single_child(root, "push", source)
    if push_element is not None:
        if len(push_element) or (push_element.text or "").strip():
            raise AgenticConfigError(
                f"XML configuration {source!r} <push> must use attributes only."
            )
        required_attributes = ("origin", "path", "format")
        if set(push_element.attrib) != set(required_attributes):
            raise AgenticConfigError(
                f"XML configuration {source!r} <push> must define only "
                "origin, path, and format attributes."
            )
        push = {}
        for attribute in required_attributes:
            value = push_element.attrib.get(attribute, "").strip()
            if not value:
                raise AgenticConfigError(
                    f"XML configuration {source!r} <push> requires a non-empty "
                    f"{attribute!r} attribute."
                )
            push[attribute] = value
        defaults = agentic.setdefault("defaults", {})
        if "push" in defaults:
            raise AgenticConfigError(
                f"XML configuration {source!r} defines push more than once."
            )
        agentic["defaults"]["push"] = push

    return {"agentic": agentic}


def _indent(element: ET.Element, level: int = 0) -> None:
    indentation = "\n" + "    " * level
    if len(element):
        if not element.text or not element.text.strip():
            element.text = indentation + "    "
        for child in element:
            _indent(child, level + 1)
        if not element[-1].tail or not element[-1].tail.strip():
            element[-1].tail = indentation
    if level and (not element.tail or not element.tail.strip()):
        element.tail = indentation


def dumps_xml(config: Dict[str, Any]) -> bytes:
    validate_config(config)
    if set(config) != {"agentic"}:
        raise AgenticConfigError(
            "XML output cannot represent configuration keys outside [agentic]."
        )
    agentic = config["agentic"]
    defaults = agentic.get("defaults", {})
    if set(agentic) - {"db-name", "server-name", "defaults"}:
        raise AgenticConfigError(
            "XML output cannot represent unsupported [agentic] settings."
        )
    if set(defaults) - {"port", "debug", "agents", "push"}:
        raise AgenticConfigError(
            "XML output cannot represent unsupported agentic.defaults settings."
        )
    for agent in defaults.get("agents", []):
        if set(agent) != {"name", "provider"}:
            raise AgenticConfigError(
                "XML output supports only name and provider for each agent."
            )
    push_value = defaults.get("push")
    if isinstance(push_value, dict) and set(push_value) - {
        "origin",
        "path",
        "format",
    }:
        raise AgenticConfigError(
            "XML output supports only origin, path, and format for push."
        )

    root = ET.Element("agentic")
    ET.SubElement(root, "db-name").text = agentic["db-name"]
    ET.SubElement(root, "server-name").text = agentic["server-name"]

    if "defaults" in agentic:
        defaults_element = ET.SubElement(root, "defaults")
        if "port" in defaults:
            ET.SubElement(defaults_element, "port").text = str(defaults["port"])
        if "debug" in defaults:
            ET.SubElement(defaults_element, "debug").text = (
                "true" if defaults["debug"] else "false"
            )
        if "agents" in defaults:
            agents_element = ET.SubElement(defaults_element, "agents")
            for agent in defaults["agents"]:
                ET.SubElement(
                    agents_element,
                    "agent",
                    {"provider": agent["provider"]},
                ).text = agent["name"]

    if "push" in defaults:
        push = get_push_setting(config)
        ET.SubElement(
            root,
            "push",
            {
                "origin": push["origin"],
                "path": push["path"],
                "format": push["format"],
            },
        )

    _indent(root)
    return ET.tostring(
        root,
        encoding="utf-8",
        xml_declaration=True,
    )
