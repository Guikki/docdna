"""Verifica a rota A+B+C com upload HTTP, leitores reais e PDFs sintéticos."""
from argparse import ArgumentParser
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient
import pymupdf

import app.main as web
from app.domain.services.forensic_evidence_graph import build_review_snapshot
from app.infrastructure.repositories.forensic_review_repository import snapshot_digest
from scripts.benchmark_pdf_readers import _payment_code, _write_fixture


def verify(artifact_dir=None):
    caption = "439685237291 769021537284 528471936024 271846359024"
    code = _payment_code(1234, 21)
    with TemporaryDirectory() as temporary:
        base = Path(temporary)
        paths = {key: base / key.lower() for key in
                 ("DATABASE_DIR", "UPLOADS_DIR", "EXTRACTED_DIR", "FINGERPRINTS_DIR")}
        with (
            patch.multiple(web.settings, **paths),
            patch.object(web.AnalysisMemoryRepository, "_analyses", {}),
            patch.object(web.BatchMemoryRepository, "_batches", {}),
            patch.object(web, "forensic_reviews", web.ForensicReviewRepository(base / "reviews.sqlite3")),
            TestClient(web.app) as client,
        ):
            positives = []
            for index, offset in enumerate((11, 29)):
                path = base / f"observado-{index}.pdf"
                _write_fixture(path, "itf", code, "12,34", offset, caption=caption)
                positives.append(path.read_bytes())
            distant = base / "controle.pdf"
            _write_fixture(distant, "itf", code, "12,34", 11, caption=caption, caption_baseline=81)
            files = [
                ("files", (filename, content, "application/pdf"))
                for filename, content in zip(
                    ("observado-a.pdf", "observado-b.pdf", "copia.pdf", "distante.pdf"),
                    (*positives, positives[0], distant.read_bytes()), strict=True,
                )
            ]
            response = client.post("/documents/batch-upload", files=files)
            response.raise_for_status()
            batch = response.json()
            assert batch["result"]["completed_documents"] == len(files)
            aid = batch["documents"][0]["analysis_id"]
            endpoint = f"/analyses/{aid}"
            graph_response = client.get(endpoint + "/evidence-graph")
            graph_response.raise_for_status()
            graph = graph_response.json()
            [finding] = _observed_findings(graph)
            [alias] = [edge for edge in graph["edges"] if edge["type"] == "same_visual_observation"]
            [target_edge] = [edge for edge in graph["edges"] if edge["from"] == finding["id"]
                             and edge["type"] == "derived_from"]
            assert alias["to"] == target_edge["to"]
            reference = finding["data"]["evidence_details"]["reference"]
            digest = sha256(positives[0]).hexdigest()
            assert reference.startswith(digest)
            evidence = client.get(endpoint + "/investigations/evidence")
            evidence.raise_for_status()
            [href] = re.findall(r'href="([^"]*/forensic-review\?finding=[^"]+)"', evidence.text)
            focused = client.get(unescape(href))
            focused.raise_for_status()
            assert code in focused.text and caption.replace(" ", "") in focused.text
            assert "Caixa da linha" in focused.text and "Regra aplicada" in focused.text
            target = build_review_snapshot(graph, target_edge["to"])
            assert sum(node["type"] == "printed_line" for node in target["dependencies"]) == 2
            line_index = target["data"]["line_index"]
            images = {}
            for region in ("overview", "line", "itf"):
                image = client.get(endpoint + f"/forensic-review/crops/{line_index}/{region}")
                image.raise_for_status()
                images[region] = image.content
            response = client.post(endpoint + "/forensic-review", data={
                "target_id": target["id"], "target_sha256": snapshot_digest(target),
                "finding_reference": reference, "finding_sha256": snapshot_digest(finding),
                "reviewer": "Revisor de teste", "decision": "inconclusive",
                "reason": "Ensaio controlado. Preservar as duas leituras originais.",
            }, follow_redirects=False)
            assert response.status_code == 303
            negative_id = batch["documents"][3]["analysis_id"]
            assert not _observed_findings(client.get(f"/analyses/{negative_id}/evidence-graph").json())
            batch_path = f"/batches/{batch['id']}/evidence-graph"
            batch_graph = client.get(batch_path).json()
            assert sum(node["type"] == "pdf_content" for node in batch_graph["nodes"]) == 3
            assert sum(node["type"] == "shared_itf" for node in batch_graph["nodes"]) == 1
            saved = web.analysis_repository.get_by_id(UUID(aid))["saved_path"]
            assert sha256(Path(saved).read_bytes()).hexdigest() == digest
            web.AnalysisMemoryRepository._analyses.clear()
            web.BatchMemoryRepository._batches.clear()
            assert client.get(batch_path).json() == batch_graph
            assert client.get(endpoint + "/evidence-graph").json() == graph
            archived_dashboard = client.get(endpoint + "/investigations/evidence")
            assert archived_dashboard.status_code == 200 and "Evidências arquivadas" in archived_dashboard.text
            assert client.get(unescape(href)).status_code == 200
            history = client.get(endpoint + "/forensic-review/history").json()
            [review] = history["reviews"]
            assert review["record_verified"] and review["finding_snapshot_verified"]
            assert review["matches_current_evidence"]
            report = client.get(endpoint + "/forensic-report.pdf")
            report.raise_for_status()
            with pymupdf.open(stream=report.content) as pdf:
                text = "".join(page.get_text() for page in pdf)
            assert "Achado revisado:" in text and "Confronto: observed_mismatch" in text
            if artifact_dir is not None:
                artifact_dir.mkdir(parents=True, exist_ok=True)
                for name, data in {"fonte.pdf": positives[0], "relatorio.pdf": report.content,
                                   **{f"{key}.png": value for key, value in images.items()}}.items():
                    (artifact_dir / name).write_bytes(data)
                for name, data in {"grafo": graph, "grafo_lote": batch_graph, "historico": history}.items():
                    (artifact_dir / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                (artifact_dir / "dashboard_arquivado.html").write_text(archived_dashboard.text, encoding="utf-8")
            return {"uploads": len(files), "sha256": digest, "finding_reference": reference,
                    "physical_observations": 1, "source_readings": 2,
                    "distant_caption_findings": 0, "archived_review_verified": True}


def _observed_findings(graph):
    return [node for node in graph["nodes"] if node["type"] == "finding"
            and node["data"]["code"] == "BARCODE_LINE_OBSERVED_MISMATCH"]


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-dir", type=Path)
    print(json.dumps(verify(parser.parse_args().artifact_dir), indent=2))
