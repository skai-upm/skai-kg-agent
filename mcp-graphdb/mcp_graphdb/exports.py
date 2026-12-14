"""Serialize query results into downloadable files (export_query, create_file)."""
import csv
import io
import json
from decimal import Decimal, InvalidOperation

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from rdflib import Graph

from .errors import InvalidArgument

XSD = "http://www.w3.org/2001/XMLSchema#"
NUMERIC = {XSD + t for t in ("integer", "int", "long", "short", "byte", "decimal", "double", "float",
                             "nonNegativeInteger", "positiveInteger", "negativeInteger", "nonPositiveInteger",
                             "unsignedInt", "unsignedLong", "unsignedShort", "unsignedByte")}

SELECT_FORMATS = ("csv", "tsv", "json", "xlsx")
GRAPH_FORMATS = {"ttl": "turtle", "nt": "nt", "jsonld": "json-ld", "rdf": "xml"}
TEXT_EXTENSIONS = ("md", "txt", "csv", "tsv", "json", "ttl", "nt", "jsonld", "rdf", "rq", "sparql")
EXCEL_MAX_ROWS = 1_048_575  # plus the header row


def formats_for(form: str) -> tuple[str, ...]:
    return SELECT_FORMATS if form == "select" else tuple(GRAPH_FORMATS)


def check_format(form: str, fmt: str) -> str:
    fmt = (fmt or "").lower().lstrip(".")
    if form == "ask":
        raise InvalidArgument("ASK queries return a single true/false; there is nothing to export.")
    allowed = formats_for(form)
    if fmt not in allowed:
        raise InvalidArgument(
            f"Format '{fmt[:20]}' is not available for {form.upper()} queries. Use one of: {', '.join(allowed)}."
        )
    return fmt


def filename_for(name: str | None, fmt: str, default_stem: str) -> str:
    """The requested name with the format's extension (the backend sanitises it further)."""
    stem = (name or "").strip() or default_stem
    for ext in (*SELECT_FORMATS, *GRAPH_FORMATS):
        if stem.lower().endswith("." + ext):
            stem = stem[: -len(ext) - 1]
            break
    return f"{stem or default_stem}.{fmt}"


def _plain(term: dict | None) -> str:
    return "" if term is None else str(term.get("value", ""))


def _excel_value(term: dict | None):
    if term is None:
        return None
    value = str(term.get("value", ""))
    if term.get("datatype") in NUMERIC:
        try:
            d = Decimal(value)
            return int(d) if d == d.to_integral_value() and "." not in value and "e" not in value.lower() else float(d)
        except (InvalidOperation, ValueError):
            pass
    return value


def _xlsx(header: list[str], rows: list[list]) -> bytes:
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("results")

    def cells(values):
        out = []
        for v in values:
            c = WriteOnlyCell(ws, value=v)
            if isinstance(v, str):
                c.data_type = "s"  # text starting with "=" stays text, never a formula
            out.append(c)
        return out

    ws.append(cells(header))
    for r in rows:
        ws.append(cells(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def select_file(variables: list[str], rows: list[dict], fmt: str) -> bytes:
    if fmt == "json":
        data = [{v: _plain(r.get(v)) if r.get(v) is not None else None for v in variables} for r in rows]
        return json.dumps({"variables": variables, "rows": data}, ensure_ascii=False, indent=1).encode()
    if fmt == "xlsx":
        if len(rows) > EXCEL_MAX_ROWS:
            raise InvalidArgument("The result has more rows than Excel allows; export it as CSV instead.")
        return _xlsx(variables, [[_excel_value(r.get(v)) for v in variables] for r in rows])
    buf = io.StringIO()
    w = csv.writer(buf, delimiter="," if fmt == "csv" else "\t", lineterminator="\r\n" if fmt == "csv" else "\n")
    w.writerow(variables)
    for r in rows:
        w.writerow([_plain(r.get(v)) for v in variables])
    return buf.getvalue().encode("utf-8")


def graph_file(g: Graph, fmt: str) -> bytes:
    out = g.serialize(format=GRAPH_FORMATS[fmt])
    return out.encode("utf-8") if isinstance(out, str) else out


def csv_to_xlsx(text: str) -> bytes:
    """create_file with an .xlsx name: the content is CSV (or TSV) and becomes one sheet of text cells."""
    sample = text[:4096]
    delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    if not rows:
        raise InvalidArgument("The content is empty; for an .xlsx file give CSV text with a header row.")
    if len(rows) > EXCEL_MAX_ROWS + 1:
        raise InvalidArgument("The content has more rows than Excel allows; save it as .csv instead.")
    return _xlsx(rows[0], rows[1:])
