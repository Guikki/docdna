from textwrap import wrap

import pymupdf


def render_forensic_report(graph, reviews, *, graph_sha256=None, render_crop=None):
    document = graph["nodes"][0]["data"]
    runtime = document.get("analysis_runtime") or {}
    entries = [
        "DocDNA | Relatório de evidências financeiras",
        f"Documento: {document['filename']}",
        f"SHA-256: {document['sha256'] or 'indisponível'}",
        f"Análise: {graph['document_id']}",
        f"SHA-256 do grafo: {graph_sha256 or 'indisponível'}",
        f"SHA-256 do backend: {runtime.get('backend_source_sha256') or 'indisponível'}",
        f"Git HEAD na análise: {runtime.get('git_head') or 'indisponível'}",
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
    entries.extend(["", "Decisões de revisão humana"])
    if not reviews:
        entries.append("Nenhuma revisão registrada.")
    for review in reviews:
        if review.get("record_verified") is False:
            entries.append("Registro de revisão com integridade divergente.")
            continue
        entries.extend([
            f"{review['recorded_at']} | {review['reviewer']} | {review['decision']}",
            "Autorização: credencial de revisão" if review.get("authorization") == "reviewer_token"
            else "Identidade declarada no registro legado",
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
        nodes = {node["id"]: node for node in graph["nodes"]}
        for edge in graph["edges"]:
            if edge["type"] != "derived_from":
                continue
            finding = nodes[edge["from"]]["data"]
            target = nodes[edge["to"]]["data"]
            details = target.get("evidence_details")
            if not details:
                continue
            page = pdf.new_page(width=595, height=842)
            page.insert_text((42, 47), "Anexo visual | Linha impressa e ITF", fontsize=13)
            reference = (finding.get("evidence_details") or {}).get("reference", "")
            page.insert_text((42, 66), reference, fontsize=9)
            page.insert_text((42, 83), f"Página de origem: {details.get('page', 'indeterminada')}", fontsize=10)
            for region, label, top, height in (
                ("line", "Linha impressa", 108, 95),
                ("itf", "ITF", 230, 125),
                ("overview", "Página original com destaques", 382, 404),
            ):
                page.insert_text((42, top), label, fontsize=10)
                image = render_crop(details, region) if render_crop else None
                if image:
                    page.insert_image(pymupdf.Rect(42, top + 7, 553, top + height), stream=image)
                else:
                    page.insert_text((42, top + 17), "Imagem indisponível ou fonte não verificável.", fontsize=9)
        return pdf.tobytes()
