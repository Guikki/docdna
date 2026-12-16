from datetime import datetime
from pathlib import Path
from dataclasses import replace
from uuid import uuid4

from fastapi import UploadFile

from app.config.settings import settings
from app.domain.builders.analysis_context_builder import (
    AnalysisContextBuilder,
)
from app.domain.concealment.services.qr_visual_concealment_correlator import (
    QrVisualConcealmentCorrelator,
)
from app.domain.detectors.barcode_numeric_line_detector import (
    BarcodeNumericLineDetector,
)
from app.domain.detectors.barcode_presence_detector import (
    BarcodePresenceDetector,
)
from app.domain.models.document import Document
from app.domain.models.analysis_context import AnalysisContext
from app.domain.services.payment_instrument_service import PaymentInstrumentService
from app.domain.services.invoice_field_extractor import InvoiceFieldExtractor
from app.domain.services.fabrication_signal_service import FabricationSignalService
from app.domain.services.context_coherence_service import ContextCoherenceService
from app.domain.services.provenance_extractor import ProvenanceExtractor
from app.domain.services.convergence_engine import ConvergenceEngine
from app.domain.services.conclusion_writer import ConclusionWriter
from app.domain.readers.ocr_reader import OcrReader
from app.domain.readers.barcode_reader import BarcodeReader
from app.domain.services.financial_reconciliation_service import (
    FinancialReconciliationService,
)
from app.domain.services.document_identifier_service import (
    DocumentIdentifierService,
)
from app.domain.services.encoded_content_inspector import (
    EncodedContentInspector,
)
from app.domain.services.qr_structural_inspector import (
    QrStructuralInspector,
)
from app.domain.prompt_injection.services.prompt_injection_analysis_service import (
    PromptInjectionAnalysisService,
)
from app.domain.prompt_injection.services.prompt_injection_visual_evidence_builder import (
    PromptInjectionVisualEvidenceBuilder,
)
from app.domain.shared.enums import DocumentStatus
from app.observability.performance_timer import (
    PerformanceTimer,
)
from app.utils.hash_utils import calculate_sha256
from app.config.runtime_identity import analysis_runtime_identity


class UploadDocumentUseCase:
    def execute(
        self,
        file: UploadFile,
    ) -> dict:
        timer = PerformanceTimer()

        with timer.measure(
            "validate_pdf"
        ):
            self._validate_pdf(
                file
            )

        upload_dir = (
            settings.UPLOADS_DIR
        )

        with timer.measure(
            "prepare_upload_directory"
        ):
            upload_dir.mkdir(
                parents=True,
                exist_ok=True,
            )

        document_id = uuid4()

        extension = ".pdf"

        stored_filename = (
            f"{document_id}{extension}"
        )

        saved_path = (
            upload_dir
            / stored_filename
        )

        with timer.measure(
            "save_file"
        ):
            with saved_path.open(
                "wb"
            ) as buffer:
                buffer.write(
                    file.file.read()
                )

        with timer.measure(
            "sha256"
        ):
            sha256 = calculate_sha256(
                saved_path
            )

        document = Document(
            id=document_id,
            original_filename=(
                file.filename
            ),
            stored_filename=(
                stored_filename
            ),
            saved_path=str(
                saved_path
            ),
            extension=extension,
            mime_type=(
                file.content_type
                or "application/pdf"
            ),
            size_bytes=(
                saved_path
                .stat()
                .st_size
            ),
            sha256=sha256,
            uploaded_at=datetime.now(),
            status=(
                DocumentStatus.RECEIVED
            ),
        )

        analysis_context_builder = (
            AnalysisContextBuilder()
        )

        analysis_context = (
            analysis_context_builder
            .build(
                document
            )
        )

        barcode_presence_detector = (
            BarcodePresenceDetector()
        )

        barcode_numeric_line_detector = (
            BarcodeNumericLineDetector()
        )

        prompt_injection_service = (
            PromptInjectionAnalysisService()
        )

        prompt_injection_visual_builder = (
            PromptInjectionVisualEvidenceBuilder()
        )

        with timer.measure(
            "barcode_presence_detector"
        ):
            barcode_presence_evidences = (
                barcode_presence_detector
                .analyze(
                    analysis_context
                )
            )

        with timer.measure(
            "barcode_numeric_line_compare"
        ):
            if isinstance(analysis_context, AnalysisContext):
                analysis_context = replace(
                    analysis_context,
                    printed_numeric_lines=barcode_numeric_line_detector.classify_candidates(analysis_context),
                )
            barcode_line_comparisons = (
                barcode_numeric_line_detector
                .compare(
                    analysis_context
                )
            )

        with timer.measure(
            "barcode_numeric_line_evidence"
        ):
            barcode_comparison_evidences = (
                barcode_numeric_line_detector
                .analyze(
                    analysis_context,
                    comparisons=barcode_line_comparisons,
                )
            )

        # CF-QA 002.2: reconciliação observacional e conservadora.
        # O resultado é preservado na análise; o achado de valor (Etapa 2) é
        # derivado dele pelo PaymentInstrumentService, logo abaixo.
        with timer.measure(
            "financial_reconciliation"
        ):
            financial_reconciliation = (
                FinancialReconciliationService()
                .reconcile(
                    barcodes=analysis_context.barcodes,
                    native_text=analysis_context.native_text,
                    ocr=analysis_context.ocr,
                    ocr_text_boxes=analysis_context.ocr_text_boxes,
                )
            )

        # Etapa 2: ITF e Pix decompostos; total impresso × valores codificados.
        payment_instrument_service = PaymentInstrumentService()
        payment_instruments = payment_instrument_service.decompose(
            analysis_context.barcodes, region_reader=self._barcode_region_reader(saved_path),
        )
        amount_divergence_evidences = payment_instrument_service.amount_divergence_evidences(
            financial_reconciliation, sha256=getattr(analysis_context, "sha256", None),
        )

        # CF-QA 003.6: somente observações etiquetadas nos textos já lidos.
        # Não modifica o score individual e não executa OCR adicional.
        document_identifiers = getattr(analysis_context, "document_identifiers", None)
        if document_identifiers is None:
            identifier_service = DocumentIdentifierService()
            document_identifiers = identifier_service.reconcile(identifier_service.extract(
                ocr_text_boxes=getattr(analysis_context, "ocr_text_boxes", ()) or (),
                native_text=analysis_context.native_text,
                ocr=analysis_context.ocr,
                normalized_document=analysis_context.normalized_document,
            ))

        # Etapa 3: campos cadastrais (titular, endereço, loja, telefone, I.E.,
        # ciclo), cada um com página, caixa, fonte e confiança. A releitura
        # local só ocorre para campos de baixa confiança, e só em PDF.
        with timer.measure("invoice_fields"):
            invoice_fields = InvoiceFieldExtractor(
                line_reader=self._line_reader(saved_path),
            ).extract(
                ocr_text_boxes=getattr(analysis_context, "ocr_text_boxes", ()) or (),
                native_text=analysis_context.native_text,
            )

        # Etapa 4: sinais estatísticos de numeração fabricada (probabilidade
        # calculada no código), com página e caixa da leitura que os sustenta.
        fabrication_signals = FabricationSignalService().build(
            barcode_line_comparisons=barcode_line_comparisons,
            numeric_line_locations=getattr(analysis_context, "numeric_line_locations", ()) or (),
            document_identifiers=document_identifiers or (),
        )

        # Etapa 5: coerência entre campos confirmados e proveniência processual.
        context_findings = ContextCoherenceService().check(invoice_fields)
        provenance = ProvenanceExtractor().extract(
            filename=getattr(document, "original_filename", None),
            pdf_info=getattr(analysis_context, "pdf_info", None),
            native_text=getattr(analysis_context, "native_text", None),
            ocr_text=getattr(analysis_context, "ocr", None),
        )

        # CF-QA 003.9.2: custo controlado em lotes grandes. Apenas PDFs
        # cujo texto nativo normalizado contenha fonte QR ou bits candidatos
        # passam pela inspeção estrutural adicional.
        with timer.measure("qr_structural_inspection"):
            if self._has_qr_structural_candidates(
                analysis_context.normalized_document
            ):
                qr_structural_findings = QrStructuralInspector().inspect_pdf(
                    str(saved_path),
                    barcodes=analysis_context.barcodes,
                )
            else:
                qr_structural_findings = []

        # CF-QA 003.9.5: corrige apenas evidencias tipograficas de spans
        # inequivocamente vinculados a um QR cujo payload foi confirmado.
        # Mantem texto branco, baixo contraste e demais achados intactos.
        # Nao reabre o PDF, nao recalcula QR e nao modifica AnalysisContext.
        with timer.measure("qr_visual_concealment_correlation"):
            visual_concealment_analysis = (
                analysis_context.visual_concealment_analysis
            )
            if qr_structural_findings:
                visual_concealment_analysis = (
                    QrVisualConcealmentCorrelator().correlate(
                        analysis=visual_concealment_analysis,
                        normalized_document=analysis_context.normalized_document,
                        qr_structural_findings=qr_structural_findings,
                    )
                )

        with timer.measure(
            "prompt_injection_analysis"
        ):
            prompt_injection_assessment = (
                prompt_injection_service
                .analyze(
                    native_text=(
                        analysis_context
                        .native_text
                    ),
                    ocr=(
                        analysis_context
                        .ocr
                    ),
                    normalized_document=(
                        analysis_context
                        .normalized_document
                    ),
                    barcodes=analysis_context.barcodes,
                    qr_structural_findings=qr_structural_findings,
                )
            )

        with timer.measure(
            "prompt_injection_visual_evidence"
        ):
            prompt_injection_locations = (
                self._build_prompt_injection_locations(
                    pdf_path=str(
                        saved_path
                    ),
                    analysis_context=(
                        analysis_context
                    ),
                    assessment=(
                        prompt_injection_assessment
                    ),
                    visual_builder=(
                        prompt_injection_visual_builder
                    ),
                )
            )

        evidences = [
            *barcode_presence_evidences,
            *barcode_comparison_evidences,
            *amount_divergence_evidences,
        ]

        performance = self._merge_performance_reports(
            primary_report=(
                timer.to_dict()
            ),
            secondary_report=(
                getattr(
                    analysis_context_builder,
                    "performance_report",
                    None,
                )
            ),
        )

        analysis = {
            "analysis_runtime": analysis_runtime_identity(),
            "id": (
                document.id
            ),

            "original_filename": (
                document.original_filename
            ),

            "stored_filename": (
                document.stored_filename
            ),

            "saved_path": (
                document.saved_path
            ),

            "extension": (
                document.extension
            ),

            "mime_type": (
                document.mime_type
            ),

            "size_bytes": (
                document.size_bytes
            ),

            "sha256": (
                document.sha256
            ),

            "uploaded_at": (
                document.uploaded_at
            ),

            "status": (
                document.status.value
            ),

            "pdf_info": (
                analysis_context.pdf_info
            ),

            "native_text": (
                analysis_context.native_text
            ),

            "ocr": (
                analysis_context.ocr
            ),

            "images": (
                analysis_context.images
            ),

            "image_fingerprints": (
                analysis_context
                .image_fingerprints
            ),

            "qrcode_fingerprints": (
                analysis_context
                .qrcode_fingerprints
            ),

            "normalized_document": (
                analysis_context
                .normalized_document
            ),

            "visual_concealment_analysis": (
                visual_concealment_analysis
            ),

            "visual_concealment_locations": (
                analysis_context
                .visual_concealment_locations
            ),

            "barcodes": (
                analysis_context.barcodes
            ),

            "printed_numeric_lines": (
                analysis_context
                .printed_numeric_lines
            ),

            "numeric_line_validations": (
                analysis_context
                .numeric_line_validations
            ),

            "numeric_line_locations": (
                analysis_context
                .numeric_line_locations
            ),

            "barcode_line_comparisons": (
                barcode_line_comparisons
            ),

            # Contrato de dados estável: valores monetários como strings.
            # Evita perda de precisão ao serializar Decimal como float.
            # Campos e proveniência persistidos para comparação futura no lote.
            "document_identifiers": document_identifiers,

            # Etapa 4: sinais estatísticos (indício técnico, não regra determinística).
            "fabrication_signals": fabrication_signals,

            # Etapa 5: coerência de contexto e proveniência (D5).
            "context_findings": context_findings,
            "provenance": provenance,

            "financial_reconciliation": (
                self._serialize_financial_reconciliation(
                    financial_reconciliation
                )
            ),

            # Etapa 2: decomposição posição a posição, com origem de cada leitura.
            "payment_instruments": payment_instruments,

            # Etapa 3: campos cadastrais com rastreabilidade por campo.
            "invoice_fields": invoice_fields,

            # Não significa QR oculto ou equivalência de payload.
            # Registros observacionais independentes do score analítico.
            "qr_structural_findings": qr_structural_findings,

            "prompt_injection_assessment": (
                prompt_injection_assessment
            ),

            "prompt_injection_locations": (
                prompt_injection_locations
            ),

            "evidences": (
                evidences
            ),

            "performance": (
                performance
            ),

            "message": (
                "Documento recebido, "
                "identificado e lido "
                "com sucesso."
            ),
        }

        # Etapa 6: relevância provisória só com os indícios do próprio
        # documento; o cruzamento do lote a recalcula com escopo "lote".
        convergence = ConvergenceEngine().evaluate(analysis, scope="documento")
        analysis.update(
            relevance=convergence["relevance"], convergence=convergence,
            conclusion=ConclusionWriter().document(analysis, convergence),
        )
        return analysis

    @staticmethod
    def _barcode_region_reader(saved_path):
        path = Path(str(saved_path)) if saved_path else None
        if path is None or path.suffix.lower() != ".pdf" or not path.exists():
            return None
        reader = BarcodeReader()
        return lambda page, bounds: reader.reread_region(str(path), page, bounds)

    @staticmethod
    def _line_reader(saved_path):
        path = Path(str(saved_path)) if saved_path else None
        if path is None or path.suffix.lower() != ".pdf" or not path.exists():
            return None
        reader = OcrReader(language="por")
        return lambda page, bounds, charset=None, scale=None: reader.read_line(
            str(path), page, bounds, charset, scale=scale)

    @staticmethod
    def _has_qr_structural_candidates(normalized_document) -> bool:
        """Gate de custo: não relê PDF sem indício nativo de QR em glifos."""
        pages = getattr(normalized_document, "pages", None) or ()
        inspected = 0
        for page in pages:
            for span in getattr(page, "text_spans", None) or ():
                inspected += 1
                if inspected > 25000:
                    return False
                font = str(getattr(span, "font_name", None) or
                           getattr(span, "font", "") or "")
                content = str(getattr(span, "text", "") or "")
                if EncodedContentInspector._is_qr_font(font):
                    return True
                if len(content) >= 32 and EncodedContentInspector._binary_bits(content):
                    return True
        return False

    @staticmethod
    def _serialize_financial_reconciliation(result) -> dict:
        """Preserva evidências financeiras de forma serializável, sem floats.

        O serviço calcula status observacional, não autenticidade ou fraude.
        A apresentação futura deve respeitar essa distinção.
        """
        return {
            "status": result.status.value,
            "message": result.message,
            "issues": list(result.issues),
            "decision_comparison_indices": list(result.decision_comparison_indices),
            "values": [
                {
                    "source": value.source,
                    "amount": str(value.amount),
                    "page_number": value.page_number,
                    "barcode_index": value.barcode_index,
                    "raw_content": value.raw_content,
                    "provenance": value.provenance,
                    "left": value.left,
                    "top": value.top,
                    "width": value.width,
                    "height": value.height,
                    "confidence": value.confidence,
                }
                for value in result.values
            ],
            "comparisons": [
                {
                    "page_number": comparison.page_number,
                    "sources": list(comparison.sources),
                    "amounts": [str(amount) for amount in comparison.amounts],
                    "relation": comparison.relation,
                    "linkage": comparison.linkage,
                    "observation_indices": list(comparison.observation_indices),
                    "message": comparison.message,
                }
                for comparison in result.comparisons
            ],
        }

    def _merge_performance_reports(
        self,
        *,
        primary_report: dict,
        secondary_report: dict | None,
    ) -> dict:
        total_seconds = float(
            primary_report.get(
                "total_seconds",
                0.0,
            )
            or 0.0
        )

        merged_stages: dict = {
            name: dict(stage)
            for name, stage
            in primary_report.get(
                "stages",
                {},
            ).items()
        }

        if isinstance(
            secondary_report,
            dict,
        ):
            secondary_stages = (
                secondary_report.get(
                    "stages",
                    {},
                )
            )

            if isinstance(
                secondary_stages,
                dict,
            ):
                for (
                    name,
                    stage,
                ) in secondary_stages.items():
                    if not isinstance(
                        stage,
                        dict,
                    ):
                        continue

                    duration_seconds = float(
                        stage.get(
                            "duration_seconds",
                            0.0,
                        )
                        or 0.0
                    )

                    calls = int(
                        stage.get(
                            "calls",
                            0,
                        )
                        or 0
                    )

                    existing = (
                        merged_stages.get(
                            name
                        )
                    )

                    if isinstance(
                        existing,
                        dict,
                    ):
                        duration_seconds += float(
                            existing.get(
                                "duration_seconds",
                                0.0,
                            )
                            or 0.0
                        )

                        calls += int(
                            existing.get(
                                "calls",
                                0,
                            )
                            or 0
                        )

                    merged_stages[
                        name
                    ] = {
                        "duration_seconds": (
                            duration_seconds
                        ),
                        "calls": calls,
                    }

        normalized_stages = {}

        for (
            name,
            stage,
        ) in merged_stages.items():
            duration_seconds = float(
                stage.get(
                    "duration_seconds",
                    0.0,
                )
                or 0.0
            )

            calls = int(
                stage.get(
                    "calls",
                    0,
                )
                or 0
            )

            average_seconds = (
                duration_seconds / calls
                if calls > 0
                else 0.0
            )

            percentage_of_total = (
                duration_seconds
                / total_seconds
                * 100.0
                if total_seconds > 0
                else 0.0
            )

            normalized_stages[
                name
            ] = {
                "duration_seconds": round(
                    duration_seconds,
                    6,
                ),
                "calls": calls,
                "average_seconds": round(
                    average_seconds,
                    6,
                ),
                "percentage_of_total": round(
                    percentage_of_total,
                    2,
                ),
            }

        return {
            "total_seconds": round(
                total_seconds,
                6,
            ),
            "stages": normalized_stages,
        }

    def _build_prompt_injection_locations(
        self,
        *,
        pdf_path: str,
        analysis_context,
        assessment,
        visual_builder: (
            PromptInjectionVisualEvidenceBuilder
        ),
    ) -> list:
        """
        Produz localização visual das evidências de
        Prompt Injection utilizando estratégia native-first.

        O documento normalizado fornece os TextSpan nativos,
        com página, bounding box e metadados tipográficos.
        As caixas OCR permanecem disponíveis como fallback
        quando a localização nativa não for possível.

        Caso não existam evidências, retorna uma coleção
        vazia. Se não houver texto nativo nem caixas OCR,
        também não há material suficiente para localização.
        """

        if assessment is None:
            return []

        assessment_evidences = getattr(
            assessment,
            "evidences",
            None,
        )

        if not assessment_evidences:
            return []

        text_boxes = getattr(
            analysis_context,
            "ocr_text_boxes",
            None,
        )

        normalized_document = getattr(
            analysis_context,
            "normalized_document",
            None,
        )

        if text_boxes is None:
            text_boxes = []

        if not isinstance(
            text_boxes,
            list,
        ):
            return []

        if (
            normalized_document is None
            and not text_boxes
        ):
            return []

        return (
            visual_builder.build(
                pdf_path=pdf_path,
                evidences=list(
                    assessment_evidences
                ),
                boxes=text_boxes,
                normalized_document=(
                    normalized_document
                ),
            )
        )

    def _validate_pdf(
        self,
        file: UploadFile,
    ) -> None:
        filename = (
            file.filename
            or ""
        )

        if not filename.lower().endswith(
            ".pdf"
        ):
            raise ValueError(
                "Apenas arquivos PDF "
                "são permitidos."
            )
