"""Convert rdflib terms and SPARQL JSON bindings to the structured, agent-readable form."""
import json

from rdflib.term import BNode, Literal, URIRef

XSD_STRING = "http://www.w3.org/2001/XMLSchema#string"
RDF_LANGSTRING = "http://www.w3.org/1999/02/22-rdf-syntax-ns#langString"


def term_json(t) -> dict | None:
    if t is None:
        return None
    if isinstance(t, URIRef):
        return {"type": "iri", "value": str(t)}
    if isinstance(t, BNode):
        return {"type": "bnode", "value": str(t)}
    if isinstance(t, Literal):
        out: dict = {"type": "literal", "value": str(t)}
        if t.language:
            out["lang"] = t.language
        elif t.datatype and str(t.datatype) not in (XSD_STRING, RDF_LANGSTRING):
            out["datatype"] = str(t.datatype)
        return out
    return {"type": "unknown", "value": str(t)}


def binding_json(b: dict | None) -> dict | None:
    """A SPARQL 1.1 JSON results binding in the same structured form as term_json."""
    if not b:
        return None
    kind, value = b.get("type"), b.get("value", "")
    if kind == "uri":
        return {"type": "iri", "value": str(value)}
    if kind == "bnode":
        return {"type": "bnode", "value": str(value)}
    if kind in ("literal", "typed-literal"):
        out: dict = {"type": "literal", "value": str(value)}
        lang, dt = b.get("xml:lang"), b.get("datatype")
        if lang:
            out["lang"] = lang
        elif dt and dt not in (XSD_STRING, RDF_LANGSTRING):
            out["datatype"] = dt
        return out
    return {"type": "unknown", "value": value if isinstance(value, str) else json.dumps(value)}
