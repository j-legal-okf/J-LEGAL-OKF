"""OKF v0.3 wire primitives. No converter or law-specific dependencies."""
from __future__ import annotations

import re

import yaml


class CoreLoader(yaml.SafeLoader):
    """Use YAML 1.2 Core implicit scalars, never PyYAML's legacy resolvers."""

    yaml_implicit_resolvers = {}

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent) or len(self.states) > 128:
            raise yaml.YAMLError("unsupported alias or excessive depth")
        return super().compose_node(parent, index)

    def construct_object(self, node, deep=False):
        kind = node.tag.removeprefix(_PREFIX)
        if kind in _SCALARS:
            if not isinstance(node, yaml.ScalarNode) or not re.fullmatch(_SCALARS[kind], node.value):
                raise yaml.YAMLError("invalid core scalar")
        elif kind not in {"str", "map", "seq"}:
            raise yaml.YAMLError("unsupported YAML tag")
        return super().construct_object(node, deep=deep)

    def construct_mapping(self, node, deep=False):
        if not isinstance(node, yaml.MappingNode):
            raise yaml.YAMLError("invalid mapping")
        result = {}
        for key, value in node.value:
            name = self.construct_object(key, deep=deep)
            if not isinstance(name, str) or name in result:
                raise yaml.YAMLError("duplicate or non-string key")
            result[name] = self.construct_object(value, deep=deep)
        return result


_PREFIX = "tag:yaml.org,2002:"
_SCALARS = {
    "null": r"(?:~|null|Null|NULL|)",
    "bool": r"(?:true|True|TRUE|false|False|FALSE)",
    "int": r"(?:[-+]?[0-9]+|0o[0-7]+|0x[a-fA-F0-9]+)",
    "float": (r"(?:[-+]?(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?"
              r"|\.(?:inf|Inf|INF))|\.(?:nan|NaN|NAN))"),
}
for _name, _pattern in _SCALARS.items():
    CoreLoader.add_implicit_resolver(_PREFIX + _name, re.compile(_pattern + r"\Z"), None)


def _integer(loader, node):
    text = loader.construct_scalar(node)
    return int(text, 0 if text.startswith(("0o", "0x")) else 10)


CoreLoader.add_constructor(_PREFIX + "int", _integer)


class CoreDumper(yaml.SafeDumper):
    """Quote ambiguous strings for both 1.1 and 1.2 readers."""


def _string(dumper, value):
    quote = any(c in value for c in "\x85\u2028\u2029") or any(re.fullmatch(pattern, value) for pattern in _SCALARS.values())
    return dumper.represent_scalar(_PREFIX + "str", value, style='"' if quote else None)


CoreDumper.add_representer(str, _string)


def split_document(text: str) -> tuple[dict, str]:
    """Split only at exact delimiter lines. Never normalize payload newlines."""
    match = re.match(r"\A---\r?\n(.*?)^---(?:\r?\n|\Z)", text, re.M | re.S)
    if match is None:
        raise ValueError("FRONTMATTER")
    value = yaml.load(match[1], Loader=CoreLoader)
    if type(value) is not dict:
        raise ValueError("FRONTMATTER")
    body = text[match.end():]
    return value, body.removeprefix("\r\n") if body.startswith("\r") else body.removeprefix("\n")
