"""Materializa um dossiê arquivado com recortes navegáveis localmente."""
from argparse import ArgumentParser
from hashlib import sha256
import re
import json
from os.path import relpath
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.frontend.exports.docdna_case_audit_html import render_case_audit_html, render_case_audit_markdown
from app.infrastructure.repositories.forensic_archive_repository import ForensicArchiveRepository
from app.main import app, templates


# Achado localizado linha × ITF: observado (INFO) ou confirmado (HIGH, Etapa 1).
LOCALIZED_LINE_FINDINGS = frozenset({"BARCODE_LINE_OBSERVED_MISMATCH", "BARCODE_LINE_MISMATCH"})



def _sheet(book, suffix: str):
    """Aba pelo nome sem o prefixo numérico: lê exportações antes e depois da renumeração (Etapa 7)."""
    for name in book.sheetnames:
        if re.sub(r"^\d+\s*-\s*", "", name) == suffix:
            return book[name]
    raise KeyError(f"Worksheet {suffix} does not exist.")

def verify_workbook(workbook, dossier):
    baseline = load_workbook(workbook, read_only=True, data_only=True)
    try:
        expected_docs = {row[8]: row[10] for row in list(_sheet(baseline, "Documentos").values)[1:]}
        expected_findings = {
            row[14] for row in list(_sheet(baseline, "Evidências").values)[1:]
            if row[2] in LOCALIZED_LINE_FINDINGS
        }
        expected_uncertain = {
            (row[1], row[5]) for row in list(_sheet(baseline, "Financeiro").values)[1:]
            if len(str(row[5])) == 40 and str(row[5]).isdigit() and "inconclus" in str(row[7]).casefold()
        }
    finally:
        baseline.close()
    observed_docs = {item["analysis_id"]: item["document"]["sha256"] for item in dossier["documents"]}
    findings = [finding for item in dossier["documents"] for finding in item["findings"]
                if finding["finding"]["data"]["code"] in LOCALIZED_LINE_FINDINGS]
    if observed_docs != expected_docs or {finding["reference"] for finding in findings} != expected_findings:
        raise ValueError("Documentos ou referências divergem do Excel de regressão.")
    if any(finding["association"] != "recorded" or len(finding["crop_urls"]) != 3 for finding in findings):
        raise ValueError("Há confronto histórico sem cadeia visual verificável.")
    observed_uncertain = {
        (item["analysis_id"], node["data"]["printed_numeric_line"])
        for item in dossier["documents"] for node in item["line_comparisons"]
        if node["data"]["status"] == "inconclusive" and len(node["data"]["printed_numeric_line"]) == 40
    }
    if not expected_uncertain.issubset(observed_uncertain):
        raise ValueError("Uma sequência histórica de 40 dígitos perdeu seu estado inconclusivo.")


def export(scope, identifier, output, workbook=None):
    endpoint = f"/{scope}/{identifier}/case-audit/DOCDNA_CASE_AUDIT"
    with TestClient(app) as client:
        response = client.get(f"{endpoint}.json")
        response.raise_for_status()
        dossier = response.json()
        if workbook:
            verify_workbook(workbook, dossier)
        output.mkdir(parents=True, exist_ok=True)
        for analysis in dossier["documents"]:
            aid = analysis["analysis_id"]
            if analysis["original"]["url"]:
                response = client.get(analysis["original"]["url"])
                response.raise_for_status()
                if sha256(response.content).hexdigest() != analysis["document"]["sha256"]:
                    raise ValueError("A resposta do original diverge do SHA-256 registrado.")
                source = ForensicArchiveRepository().load("analysis", aid)["source"]
                relative = Path(relpath(source, output)).as_posix()
                analysis["original"]["url"] = quote(relative)
            for finding in analysis["findings"]:
                for region, url in finding["crop_urls"].items():
                    response = client.get(url)
                    response.raise_for_status()
                    index = finding["target"]["data"]["line_index"]
                    asset = Path("recortes") / aid / f"linha-{index}-{region}.png"
                    (output / asset).parent.mkdir(parents=True, exist_ok=True)
                    (output / asset).write_bytes(response.content)
                    finding["crop_urls"][region] = asset.as_posix()
    (output / "DOCDNA_CASE_AUDIT.json").write_text(json.dumps(dossier, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "DOCDNA_CASE_AUDIT.md").write_text(render_case_audit_markdown(dossier), encoding="utf-8")
    (output / "DOCDNA_CASE_AUDIT.html").write_text(render_case_audit_html(dossier, templates.env), encoding="utf-8")
    return dossier


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("analyses", "batches"))
    parser.add_argument("id", type=UUID)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--workbook", type=Path)
    args = parser.parse_args()
    export(args.scope, args.id, args.output_dir, args.workbook)
