import json


SOURCE_LABELS = {"PRINTED": "Impresso", "ITF": "ITF", "PIX": "Pix"}


def _rows(value, field=""):
    if isinstance(value, dict) and value:
        for key, item in value.items():
            yield from _rows(item, f"{field}.{key}" if field else key)
    elif isinstance(value, list) and value and any(isinstance(item, dict) for item in value):
        for index, item in enumerate(value, 1):
            yield from _rows(item, f"{field}[{index}]")
    else:
        yield field, value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _entry(title, payload, *, text="", links=None, images=None, summary=None, anchor=None):
    return {
        "title": title, "text": text, "rows": list(_rows(payload)) if payload else [],
        "links": links or {}, "images": images or {}, "summary": summary or {}, "anchor": anchor,
    }


def case_sections(dossier):
    sections = []
    if dossier["missing_analysis_ids"]:
        sections.append({"title": "Análises indisponíveis", "entries": [
            _entry("Referências", {"ids": dossier["missing_analysis_ids"]}),
        ]})
    for analysis in dossier["documents"]:
        original = analysis["original"]
        entries = [_entry("Identidade e integridade", {
            "analysis_id": analysis["analysis_id"], "document": analysis["document"],
            "graph_sha256": analysis["graph_sha256"], "source_status": original["status"],
        }, links={"Abrir PDF original": original["url"]} if original["url"] else {})]
        for finding in analysis["findings"]:
            data = finding.get("target", {}).get("data", {})
            details = data.get("evidence_details") or {}
            texts = {
                "recorded": data.get("message", ""),
                "unavailable": "Vínculo localizado indisponível no registro.",
                "inconsistent": "A associação registrada não confere com as observações do grafo.",
            }
            entries.append(_entry(
                finding["finding"]["data"]["title"],
                {key: value for key, value in finding.items() if key != "crop_urls"},
                text=texts[finding["association"]],
                anchor=(f"{analysis['analysis_id']}:{finding['reference']}" if dossier["scope"] == "batch"
                        else finding["reference"]),
                summary={
                    "Página": details["page"], "Linha impressa": data["printed_numeric_line"],
                    "ITF decodificado": data["detected_barcode"], "Confronto": data["status"],
                    "Regra aplicada": details.get("technical_rule"),
                    "Proveniência": data.get("provenance"),
                    "Linha (OCR 2×, x₀ y₀ x₁ y₁)": details.get("line_bounds_ocr"),
                    "ITF (pontos PDF, x y largura altura)": details.get("itf_bounds_pdf"),
                } if data else {},
                images={label: finding["crop_urls"][key] for key, label in (
                    ("line", "Linha impressa"), ("itf", "ITF decodificado"), ("overview", "Página localizada")
                ) if key in finding["crop_urls"]},
                links={"Abrir revisão": (
                    f"/analyses/{analysis['analysis_id']}/forensic-review?finding={finding['reference']}"
                )} if finding["association"] == "recorded" else {},
            ))
        if not analysis["findings"]:
            entries.append(_entry("Achados financeiros", {}, text="Nenhum achado financeiro registrado."))
        for source, values in analysis["financial_values"].items():
            entries.append(_entry(SOURCE_LABELS[source], {"observações": values},
                                  text=" · ".join(
                                      f"R$ {node['data']['amount']} (página {node['data'].get('page_number') or 'indeterminada'})"
                                      for node in values
                                  ) if values else "Nenhum valor registrado para esta fonte."))
        entries.append(_entry("Conciliação financeira", {
            "comparações": analysis["financial_comparisons"], "decisões": analysis["financial_decisions"],
            "relações": analysis["financial_relations"], "códigos de origem": analysis["financial_barcode_sources"],
        }, text=" ".join(node["data"]["message"] for node in analysis["financial_comparisons"])
           or "Nenhum vínculo entre fontes foi registrado."))
        entries.append(_entry("Leituras, validações e confrontos", {
            "linhas": analysis["printed_lines"], "validações": analysis["validations"],
            "confrontos": analysis["line_comparisons"],
        }))
        entries.append(_entry("Observações cadastrais", {"identificadores": analysis["identifiers"]}, text=(
            "" if analysis["identifier_observations_available"]
            else "Este registro não contém observações cadastrais estruturadas."
        )))
        sections.append({"title": analysis["document"].get("filename") or analysis["analysis_id"], "entries": entries})
    relations = dossier["relations"]
    if dossier["scope"] == "batch":
        sections.append({"title": "Relações entre documentos", "entries": [
            _entry("ITFs repetidos", {"relações": relations["shared_itf"]}),
            _entry("Identificadores coincidentes", {"relações": relations["shared_identifiers"]}),
        ]})
    return sections


def render_case_audit_html(dossier, templates):
    return templates.get_template("pages/forensic_case_audit.html").render(
        dossier=dossier, sections=case_sections(dossier),
    )


def _md(text):
    replacements = {"&": "&amp;", "<": "&lt;", ">": "&gt;", "|": "&#124;",
                    "[": "&#91;", "]": "&#93;", chr(96): "&#96;", "\n": " ", "\r": " "}
    for original, escaped in replacements.items():
        text = str(text).replace(original, escaped)
    return text


def render_case_audit_markdown(dossier):
    lines = ["# Dossiê forense DocDNA", "", _md(dossier["id"])]
    for section in case_sections(dossier):
        lines.extend(["", f"## {_md(section['title'])}"])
        for entry in section["entries"]:
            lines.extend(["", f"### {_md(entry['title'])}", ""])
            if entry["text"]:
                lines.extend([_md(entry["text"]), ""])
            if entry["summary"]:
                lines.extend(f"- **{_md(label)}** · {_md(value)}" for label, value in entry["summary"].items())
                lines.append("")
            lines.extend(f"[{_md(label)}]({url})" for label, url in entry["links"].items())
            lines.extend(f"![{_md(label)}]({url})" for label, url in entry["images"].items())
            if entry["rows"]:
                lines.extend(["", "| Campo | Evidência |", "| --- | --- |"])
                lines.extend(f"| {_md(field)} | {_md(value)} |" for field, value in entry["rows"])
    return "\n".join(lines) + "\n"
