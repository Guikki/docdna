from collections import defaultdict
from dataclasses import asdict
from hashlib import sha256
import re
from typing import Any

from app.domain.models.barcode_line_comparison import visual_observation_key


def build_evidence_graph(analysis: dict[str, Any]) -> dict[str, Any]:
    """Project the stored analysis without running detectors or changing conclusions."""
    document_id = f"analysis:{analysis['id']}"
    nodes = {}
    edges = []
    comparisons_by_reference = {}
    first_by_observation = {}

    def add(kind, key, data):
        node_id = f"{document_id}:{kind}:{key}"
        nodes[node_id] = {"id": node_id, "type": kind, "data": data}
        edges.append({"from": document_id, "to": node_id, "type": "contains"})
        return node_id

    def link(source, target, relationship):
        if target in nodes:
            edges.append({"from": source, "to": target, "type": relationship})

    nodes[document_id] = {
        "id": document_id, "type": "document",
        "data": {"filename": analysis.get("original_filename"), "sha256": analysis.get("sha256")},
    }
    if analysis.get("analysis_runtime") is not None:
        nodes[document_id]["data"]["analysis_runtime"] = analysis["analysis_runtime"].copy()
    if "document_identifiers" in analysis:
        nodes[document_id]["data"]["document_identifiers_captured"] = True
        for index, identifier in enumerate(analysis["document_identifiers"] or [], 1):
            add("document_identifier", index, identifier)
    for line in analysis.get("printed_numeric_lines") or []:
        add("printed_line", line.line_index, asdict(line))
    for barcode in analysis.get("barcodes") or []:
        add("barcode", barcode.barcode_index, {
            "symbol": barcode.format, "content": barcode.content, "page": barcode.page_number,
            "location_pdf": asdict(barcode.location) if barcode.location else None,
        })
    for validation in analysis.get("numeric_line_validations") or []:
        node = add("normative_validation", validation.line_index, {**asdict(validation), "status": validation.status.value})
        link(node, f"{document_id}:printed_line:{validation.line_index}", "evaluates")
    for comparison in analysis.get("barcode_line_comparisons") or []:
        node = add("line_barcode_comparison", comparison.line_index, {**asdict(comparison), "status": comparison.status.value})
        observation_key = visual_observation_key(comparison)
        if observation_key is not None:
            first = first_by_observation.setdefault(observation_key, node)
            if first != node:
                link(node, first, "same_visual_observation")
        link(node, f"{document_id}:printed_line:{comparison.line_index}", "compares")
        if comparison.barcode_index is not None:
            link(node, f"{document_id}:barcode:{comparison.barcode_index}", "compares")
        reference = (comparison.evidence_details or {}).get("reference")
        if reference:
            comparisons_by_reference.setdefault(reference, []).append(node)
    for index, finding in enumerate(analysis.get("evidences") or [], start=1):
        node = add("finding", index, asdict(finding))
        reference = (finding.evidence_details or {}).get("reference")
        targets = comparisons_by_reference.get(reference, ())
        if len(targets) == 1:
            link(node, targets[0], "derived_from")
    reconciliation = analysis.get("financial_reconciliation") or {}
    if reconciliation:
        for index, observation in enumerate(reconciliation.get("values") or [], 1):
            node = add("financial_observation", index, observation)
            barcode_index = observation.get("barcode_index")
            if barcode_index is not None:
                barcode_id = f"{document_id}:barcode:{barcode_index}"
                barcode = nodes.get(barcode_id, {}).get("data")
                if (
                    barcode and observation.get("page_number") is not None
                    and barcode["page"] == observation["page_number"]
                    and barcode["content"] == observation.get("raw_content")
                ):
                    link(node, barcode_id, "read_from")
        for index, comparison in enumerate(reconciliation.get("comparisons") or [], 1):
            node = add("financial_comparison", index, comparison)
            for observation_index in comparison.get("observation_indices", ()):
                link(node, f"{document_id}:financial_observation:{observation_index}", "compares")
        decision = add("financial_decision", 1, {
            "status": reconciliation.get("status"), "message": reconciliation.get("message"),
        })
        for index in reconciliation.get("decision_comparison_indices", ()):
            link(decision, f"{document_id}:financial_comparison:{index}", "based_on")
    return {"document_id": document_id, "nodes": list(nodes.values()), "edges": edges}


def build_review_snapshot(graph, target_id):
    nodes = {node["id"]: node for node in graph["nodes"]}
    target = nodes.get(target_id)
    if target is None or target["type"] not in {"line_barcode_comparison", "financial_comparison"}:
        return None
    dependencies = {target_id}
    relations = [edge for edge in graph["edges"]
                 if edge["type"] == "same_visual_observation" and edge["to"] == target_id]
    dependencies.update(edge["from"] for edge in relations)
    for relationship in ("compares", "read_from"):
        for edge in graph["edges"]:
            if edge["type"] == relationship and edge["from"] in dependencies:
                dependencies.add(edge["to"])
                relations.append(edge)
    return {
        **target,
        "document": nodes[graph["document_id"]],
        "dependencies": [nodes[node_id] for node_id in sorted(dependencies - {target_id})],
        "relations": relations,
    }


def find_finding_target(graph, reference):
    nodes = {node["id"]: node for node in graph["nodes"]}
    findings = [
        node for node in nodes.values() if node["type"] == "finding"
        and (node["data"].get("evidence_details") or {}).get("reference") == reference
    ]
    if len(findings) != 1:
        return None
    finding = findings[0]
    targets = [
        nodes[edge["to"]] for edge in graph["edges"]
        if edge["from"] == finding["id"] and edge["type"] == "derived_from"
        and edge["to"] in nodes and nodes[edge["to"]]["type"] == "line_barcode_comparison"
    ]
    if len(targets) != 1:
        return None
    return finding, targets[0]


def build_batch_evidence_graph(analyses):
    return merge_evidence_graphs(build_evidence_graph(analysis) for analysis in analyses)


def reconstruct_finding(graph, reference):
    selected = find_finding_target(graph, reference)
    if selected is None:
        return None
    finding, target = selected
    snapshot = build_review_snapshot(graph, target["id"])
    observation_ids = {node["id"] for node in snapshot["dependencies"]}
    nodes = {node["id"]: node for node in graph["nodes"]}
    evaluations = [
        edge for edge in graph["edges"]
        if edge["type"] == "evaluates" and edge["to"] in observation_ids
        and nodes.get(edge["from"], {}).get("type") == "normative_validation"
    ]
    return {
        "finding": finding,
        "target": snapshot,
        "validations": [nodes[node_id] for node_id in sorted({edge["from"] for edge in evaluations})],
        "relations": [{"from": finding["id"], "to": target["id"], "type": "derived_from"}, *evaluations],
    }


def merge_evidence_graphs(graphs):
    nodes = []
    edges = []
    by_itf = defaultdict(list)
    documents_by_digest = defaultdict(list)
    for graph in sorted(graphs, key=lambda item: item["document_id"]):
        nodes.extend(graph["nodes"])
        edges.extend(graph["edges"])
        digest = graph["nodes"][0]["data"].get("sha256")
        digest = digest.lower() if isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest) else None
        if digest:
            documents_by_digest[digest].append(graph["document_id"])
        for node in graph["nodes"]:
            if node["type"] != "barcode":
                continue
            data = node["data"]
            if digest and data["symbol"].upper() in {"ITF", "I2OF5", "INTERLEAVED2OF5"} and data["content"]:
                by_itf[data["content"]].append((digest, node["id"]))
    for digest, analyses in sorted(documents_by_digest.items()):
        pdf_id = f"pdf_sha256:{digest}"
        nodes.append({"id": pdf_id, "type": "pdf_content", "data": {"sha256": digest}})
        edges.extend({"from": analysis, "to": pdf_id, "type": "represents_pdf"} for analysis in analyses)
    for content, occurrences in sorted(by_itf.items()):
        if len({document for document, _ in occurrences}) < 2:
            continue
        shared_id = "shared_itf:" + sha256(content.encode()).hexdigest()
        nodes.append({"id": shared_id, "type": "shared_itf", "data": {
            "content": content, "method": "exact_decoded_content", "scope": "documentary_observation",
        }})
        edges.extend({"from": node, "to": shared_id, "type": "same_decoded_content"}
                     for _, node in occurrences)
    return {"nodes": nodes, "edges": edges}
