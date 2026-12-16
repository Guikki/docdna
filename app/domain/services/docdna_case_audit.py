from collections import defaultdict
from math import isfinite
from pathlib import Path

from app.domain.services.document_identifier_service import DocumentIdentifierService
from app.domain.services.forensic_evidence_graph import merge_evidence_graphs, reconstruct_finding
from app.infrastructure.repositories.forensic_review_repository import snapshot_digest
from app.utils.hash_utils import calculate_sha256


def source_status(path, expected):
    if not path or not expected:
        return "unavailable"
    try:
        return "verified" if calculate_sha256(Path(path)) == expected else "mismatch"
    except OSError:
        return "unavailable"


def _bounds(value):
    return isinstance(value, (list, tuple)) and len(value) == 4 and all(
        type(coordinate) in (int, float) and isfinite(coordinate) for coordinate in value
    )


def _located_finding(graph, node, document, base, verified):
    details = node["data"].get("evidence_details") or {}
    reference = details.get("reference")
    result = {
        "reference": reference, "finding": node, "finding_sha256": snapshot_digest(node),
        "association": "unavailable", "crop_urls": {},
    }
    reconstructed = reconstruct_finding(graph, reference) if reference else None
    if reconstructed is None:
        return result
    target = reconstructed["target"]
    data = target["data"]
    comparison = data.get("evidence_details") or {}
    digest = document.get("sha256")
    expected_reference = f"{digest}:linha:{data['line_index']}:itf:{data['barcode_index']}"
    barcode_id = f"{graph['document_id']}:barcode:{data['barcode_index']}"
    line_id = f"{graph['document_id']}:printed_line:{data['line_index']}"
    dependencies = {item["id"]: item for item in target["dependencies"]}
    barcode = dependencies.get(barcode_id, {}).get("data", {})
    line = dependencies.get(line_id, {}).get("data", {})
    compared = {edge["to"] for edge in target["relations"]
                if edge["type"] == "compares" and edge["from"] == target["id"]}
    page = comparison.get("page")
    line_box = comparison.get("line_bounds_ocr")
    barcode_box = comparison.get("itf_bounds_pdf")
    barcode_location = barcode.get("location_pdf") or {}
    recorded_box = barcode_location.get("bounding_box") or {}
    line_location = line.get("contextual_metadata") or {}
    recorded_line_box = line_location.get("bounds_ocr_pixels")
    if (
        not digest or reference != expected_reference
        or comparison.get("reference") != reference
        or details.get("pdf_sha256") != digest or comparison.get("pdf_sha256") != digest
        or type(page) is not int or page < 1 or details.get("page") != page or barcode.get("page") != page
        or barcode_location.get("page_number") not in (None, page)
        or line_location.get("page_number") not in (None, page)
        or compared != {line_id, barcode_id}
        or not line or not barcode
        or line.get("normalized_content") != data.get("printed_numeric_line")
        or barcode.get("content") != data.get("detected_barcode")
        or barcode.get("symbol") != "ITF" or comparison.get("barcode_format") != "ITF"
        or details.get("line_bounds_ocr") != line_box or details.get("itf_bounds_pdf") != barcode_box
        or (recorded_line_box is not None and (
            not _bounds(recorded_line_box) or not _bounds(line_box)
            or tuple(recorded_line_box) != tuple(line_box)
        ))
        or (recorded_box and _bounds(barcode_box) and tuple(barcode_box) != tuple(
            recorded_box.get(key) for key in ("x", "y", "width", "height")
        ))
    ):
        return {**result, "association": "inconsistent"}
    crops = {}
    if (
        verified and _bounds(line_box) and _bounds(barcode_box)
        and line_box[2] > line_box[0] and line_box[3] > line_box[1]
        and barcode_box[2] > 0 and barcode_box[3] > 0
    ):
        crop_base = f"{base}/forensic-review/crops/{data['line_index']}"
        crops = {region: f"{crop_base}/{region}" for region in ("line", "itf", "overview")}
    return {**result, **reconstructed, "association": "recorded", "crop_urls": crops}


def build_analysis_dossier(analysis_id, package):
    graph = package["graph"]
    document = next(node["data"] for node in graph["nodes"] if node["id"] == graph["document_id"])
    base = f"/analyses/{analysis_id}"
    integrity = source_status(package.get("source"), document.get("sha256"))
    by_type = defaultdict(list)
    for node in graph["nodes"]:
        by_type[node["type"]].append(node)
    observations = by_type["financial_observation"]
    groups = {source: [node for node in observations if node["data"].get("source") == source]
              for source in ("PRINTED", "ITF", "PIX")}
    financial_relations = [edge for edge in graph["edges"] if edge["type"] in {"read_from", "based_on"}
                           or (edge["type"] == "compares" and ":financial_comparison:" in edge["from"])]
    financial_sources = {edge["to"] for edge in financial_relations if edge["type"] == "read_from"}
    return {
        "analysis_id": str(analysis_id),
        "document": document,
        "graph_sha256": snapshot_digest(graph),
        "original": {"status": integrity, "url": f"{base}/case-audit/original.pdf" if integrity == "verified" else None},
        "findings": [_located_finding(graph, node, document, base, integrity == "verified")
                     for node in by_type["finding"]
                     if node["data"]["code"].startswith(("BARCODE_LINE_", "PAYMENT_LINE_"))],
        "printed_lines": by_type["printed_line"],
        "validations": by_type["normative_validation"],
        "line_comparisons": by_type["line_barcode_comparison"],
        "financial_values": groups,
        "financial_comparisons": by_type["financial_comparison"],
        "financial_decisions": by_type["financial_decision"],
        "financial_relations": financial_relations,
        "financial_barcode_sources": [node for node in by_type["barcode"] if node["id"] in financial_sources],
        "identifiers": by_type["document_identifier"],
        "identifier_observations_available": (
            bool(by_type["document_identifier"]) or document.get("document_identifiers_captured", False)
        ),
    }


def build_case_audit(scope, identifier, packages, missing=()):
    packages = list(packages)
    documents = [build_analysis_dossier(aid, package) for aid, package in packages]
    itf = []
    identifier_matches = []
    if scope == "batch":
        merged = merge_evidence_graphs(package["graph"] for _, package in packages)
        nodes = {node["id"]: node for node in merged["nodes"]}
        by_shared = defaultdict(list)
        for edge in merged["edges"]:
            if edge["type"] == "same_decoded_content":
                by_shared[edge["to"]].append(nodes[edge["from"]])
        itf = [{"id": node_id, **nodes[node_id]["data"], "occurrences": occurrences}
               for node_id, occurrences in by_shared.items()]
        identifier_input = [{
            "id": item["analysis_id"], "original_filename": item["document"].get("filename"),
            "sha256": item["document"].get("sha256"),
            "document_identifiers": [node["data"] for node in item["identifiers"]],
        } for item in documents]
        digests = {item["id"]: item["sha256"] for item in identifier_input}
        for match in DocumentIdentifierService().compare(identifier_input):
            if match["relation"] != "EXACT":
                continue
            hashes = {digests[participant["analysis_id"]] for participant in match["participants"]}
            if len(hashes - {None, ""}) >= 2:
                relation_id = snapshot_digest([match["kind"], match["value"]])
                identifier_matches.append({"id": f"shared_identifier:{relation_id}", **match})
    return {
        "schema_version": 1, "scope": scope, "id": str(identifier),
        "documents": documents, "missing_analysis_ids": list(missing),
        "relations": {"shared_itf": itf, "shared_identifiers": identifier_matches},
    }
