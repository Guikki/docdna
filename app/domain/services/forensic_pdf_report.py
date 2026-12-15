from textwrap import wrap

import pymupdf


def render_forensic_report(graph, reviews, *, graph_sha256=None):
    document = graph["nodes"][0]["data"]
    entries = [
        "DocDNA | Relatório de evidências financeiras",
        f"Documento: {document['filename']}",
        f"SHA-256: {document['sha256'] or 'indisponível'}",
        f"Análise: {graph['document_id']}",
        f"SHA-256 do grafo: {graph_sha256 or 'indisponível'}",
        "",
        "Resultados determinísticos",
    ]
    for node in graph["nodes"]:
        data = node["data"]
        if node["type"] == "normative_validation":
            entries.extend([f"Linha {data['line_index']} | Normativa: {data['status']}", data["message"]])
        if node["type"] == "line_barcode_comparison":
            entries.extend([
                f"Linha {data['line_index']} | Confronto: {data['status']}",
                f"Leitura impressa: {data['printed_numeric_line']}",
                f"Código detectado: {data['detected_barcode'] or 'sem associação'}",
                data["message"],
                data["provenance"] or "",
            ])
        if node["type"] == "financial_observation":
            entries.append(
                f"Observação {node['id'].rsplit(':', 1)[-1]} | {data['source']} "
                f"| R$ {data['amount']} | Página {data['page_number'] or 'indeterminada'} | {data['provenance']}"
            )
        if node["type"] == "financial_comparison":
            indices = ", ".join(str(index) for index in data.get("observation_indices", ()))
            entries.extend([
                f"Comparação {node['id'].rsplit(':', 1)[-1]} | {data['relation']} | {data['linkage']}",
                data["message"],
                f"Observações registradas: {indices or 'sem vínculo explícito'}",
            ])
        if node["type"] == "financial_decision":
            entries.extend([f"Reconciliação: {data['status']}", data["message"] or ""])
            basis = [edge["to"].rsplit(":", 1)[-1] for edge in graph["edges"]
                     if edge["from"] == node["id"] and edge["type"] == "based_on"]
            if basis:
                entries.append(f"Comparações que sustentam a decisão: {', '.join(basis)}")
    entries.extend(["", "Decisões de revisão humana (autor declarado)"])
    if not reviews:
        entries.append("Nenhuma revisão registrada.")
    for review in reviews:
        if review.get("record_verified") is False:
            entries.append("Registro de revisão com integridade divergente.")
            continue
        entries.extend([
            f"{review['recorded_at']} | {review['reviewer']} | {review['decision']}",
            f"Registro: {review['id']} | Alvo: {review['target_id']}",
            review["reason"],
        ])
        if review.get("target_sha256"):
            entries.append(f"SHA-256 do alvo: {review['target_sha256']}")
        if review.get("record_sha256"):
            entries.append(f"SHA-256 do registro: {review['record_sha256']}")
        if review.get("finding_reference"):
            entries.extend([
                f"Achado revisado: {review['finding_reference']}",
                f"SHA-256 do achado: {review['finding_sha256']}",
            ])
        for dependency in (review.get("target_snapshot") or {}).get("dependencies", ()):
            entries.append(f"Origem revisada: {dependency['id']}")
    entries.extend(["", "O confronto observacional documenta leituras. Autenticidade e fraude exigem evidência própria."])
    with pymupdf.open() as pdf:
        pdf.set_metadata({"title": "DocDNA - Relatório de evidências financeiras", "creator": "DocDNA"})
        page = pdf.new_page(width=595, height=842)
        y = 50
        for entry in entries:
            for paragraph in entry.splitlines() or [""]:
                for line in wrap(paragraph, width=84) or [""]:
                    if y > 790:
                        page = pdf.new_page(width=595, height=842)
                        y = 50
                    page.insert_text((42, y), line, fontsize=10, fontname="cour")
                    y += 13
        return pdf.tobytes()
