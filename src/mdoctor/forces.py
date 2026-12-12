"""Check one externally decomposed force frame without loading an engine."""
import csv
import math
from decimal import Decimal, InvalidOperation

from .io import read_lines
from .model import SCHEMA_VERSION, VERSION
from .sampling import _label, _number


def _atom(token):
    try:
        value = Decimal(token)
    except InvalidOperation:
        raise ValueError("Expected a positive integer atom ID.") from None
    if not value.is_finite() or not 0 < value < 2**63 or value != value.to_integral_value():
        raise ValueError("Expected a positive integer atom ID.")
    return int(value)


def _record(header, line):
    try:
        cells = next(csv.reader([line], strict=True))
    except csv.Error:
        raise ValueError("Expected one comma-separated record per line.") from None
    if header and len(cells) != len(header):
        raise ValueError("Record length differs from the force header.")
    return cells


def _resultant(vectors, terms):
    return [math.fsum(vectors[k][i] for k in terms) for i in range(3)]


def force_audit(path, *, total, terms, unit, tolerance, replace=None):
    """Compare signed components with a recorded total, then optionally replace one term."""
    tolerance = _number(tolerance, "absolute component tolerance")
    _label(unit, "shared force unit")
    if tolerance < 0 or not isinstance(terms, (list, tuple)) or not 2 <= len(terms) <= 32:
        raise ValueError("Choose 2–32 component terms and a nonnegative tolerance.")
    names = [total, *terms]
    variants = None
    if replace is not None:
        if not isinstance(replace, (list, tuple)) or len(replace) != 2 or replace[0] not in terms:
            raise ValueError("Replace a listed component with a distinct alternative.")
        names.append(replace[1])
        variants = [replace[1] if t == replace[0] else t for t in terms]
    for name in names:
        if _label(name, "force prefix").split() != [name]:
            raise ValueError("Use single-token vector prefixes.")
    if len(set(names)) != len(names):
        raise ValueError("Use distinct vector prefixes.")
    seen = set()
    peaks = {}
    residual = None
    trial = None
    with read_lines(path) as src:
        stream = iter(src)
        header = _record(None, next(stream, (0, ""))[1])
        if "id" not in header or len(set(header)) != len(header) or len(header) > 4096:
            raise ValueError("Expected a unique CSV header including id.")
        id_col = header.index("id")
        try:
            cols = {k: [header.index(k + "_" + a) for a in "xyz"] for k in names}
        except ValueError:
            raise ValueError("Each selected vector needs _x, _y and _z columns.") from None
        for n, line in stream:
            if not line.strip():
                continue
            cells = _record(header, line)
            atom = _atom(cells[id_col])
            if atom in seen or len(seen) >= 1_000_000:
                raise ValueError("Use one frame with unique IDs and at most one million atoms.")
            seen.add(atom)
            vectors = {
                k: [_number(float(cells[i]), "component") for i in col] for k, col in cols.items()
            }
            norms = {k: math.hypot(*v) for k, v in vectors.items()}
            for k in names:
                if k not in peaks or norms[k] > peaks[k]["norm"]:
                    peaks[k] = dict(atom=atom, line=n, norm=norms[k])
            if peaks[total]["line"] == n:
                at_peak = dict(atom=atom, line=n, vectors=vectors, norms=norms)
            predicted = _resultant(vectors, terms)
            delta = max(abs(a - b) for a, b in zip(predicted, vectors[total], strict=True))
            if residual is None or delta > residual["value"]:
                residual = dict(atom=atom, line=n, value=delta)
            if variants:
                alternative = math.hypot(*_resultant(vectors, variants))
                if trial is None or alternative > trial["norm"]:
                    trial = dict(atom=atom, line=n, norm=alternative)
    if not seen:
        raise ValueError("No force records.")
    ok = residual["value"] <= tolerance
    if ok:
        largest = max(at_peak["norms"][k] for k in terms)
        at_peak["largest_terms"] = [k for k in terms if at_peak["norms"][k] == largest]
    return dict(
        kind="forces",
        tool_version=VERSION,
        schema_version=SCHEMA_VERSION,
        status="consistent" if ok else "inconsistent",
        name=src.name,
        sha256=src.sha256,
        total=total,
        terms=list(terms),
        unit=unit,
        atoms=len(seen),
        peaks=peaks,
        at_peak=at_peak,
        residual=residual,
        tolerance=tolerance,
        replacement=replace,
        alternative_peak=trial if ok else None,
        limitations=[
            "Single supplied frame. Verify atom identity, units and decomposition provenance independently.",
            "Peaks use the first maximum in file order. Magnitudes do not add. A large term alone cannot establish causation.",
            "Replacing one vector is arithmetic at fixed geometry. No physical re-evaluation or trajectory prediction.",
        ],
    )


def force_rows(r):
    yield "Component closure", r["status"]
    yield "Frame", f"{r['name']} · {r['atoms']} atoms · {r['unit']}"
    p = r["at_peak"]
    yield "Peak total", f"Atom {p['atom']} · line {p['line']} · {p['norms'][r['total']]:.10g}"
    for k in r["terms"]:
        yield k, f"{p['norms'][k]:.10g} at peak atom · global maximum {r['peaks'][k]['norm']:.10g}"
    yield "Max component residual", f"{r['residual']['value']:.8g} · tolerance {r['tolerance']}"
    if r["status"] == "consistent":
        yield "Largest term at peak atom", ", ".join(p["largest_terms"])
        alt = r["alternative_peak"]
        if alt:
            yield (
                "Fixed-frame substitution",
                f"{' → '.join(r['replacement'])} · peak {alt['norm']:.10g} on atom {alt['atom']}",
            )
    else:
        yield "Withheld", "Verify component identity, units, order and source before attribution."
