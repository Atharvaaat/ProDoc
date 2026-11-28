"""Document classification. The built-in provider is a transparent keyword-scoring baseline;
an LLM / fine-tuned classifier slots in as another provider without changing callers."""

import math
import re

from prodoc.engines.base import EngineInfo, EngineResult, JobContext, ProcessingEngine, Provider

# label -> weighted cue phrases (lowercase, matched on word boundaries)
LABELS: dict[str, dict[str, float]] = {
    "invoice": {"invoice": 3, "invoice number": 3, "bill to": 2, "amount due": 2, "subtotal": 1.5,
                "gst": 1, "gstin": 2, "vat": 1, "due date": 1, "total": 0.5, "tax invoice": 3, "qty": 1},
    "receipt": {"receipt": 3, "paid": 1, "cashier": 2, "change due": 2, "thank you for your purchase": 2},
    "contract": {"agreement": 2.5, "hereinafter": 3, "party": 1, "parties": 1.5, "whereas": 2.5,
                 "terms and conditions": 1.5, "indemnif": 2, "governing law": 2.5, "termination": 1.5,
                 "in witness whereof": 3, "obligations": 1},
    "resume": {"curriculum vitae": 3, "resume": 2, "work experience": 2.5, "education": 1.5, "skills": 1.5,
               "linkedin": 1, "certifications": 1, "professional summary": 2, "projects": 0.5},
    "research_paper": {"abstract": 2.5, "introduction": 1, "related work": 2.5, "methodology": 1.5,
                       "references": 1.5, "et al": 2, "doi": 1.5, "arxiv": 2, "conclusion": 1, "results": 0.5},
    "letter": {"dear": 2, "sincerely": 2.5, "regards": 1.5, "yours faithfully": 2.5, "to whom it may concern": 3},
    "form": {"signature": 1, "please fill": 2, "applicant": 1.5, "date of birth": 1.5, "checkbox": 1,
             "application form": 3, "for office use only": 3},
    "financial_statement": {"balance sheet": 3, "statement of account": 3, "opening balance": 2,
                            "closing balance": 2, "credit": 0.5, "debit": 0.5, "transaction": 1},
    "book": {"chapter": 2, "table of contents": 2, "contents": 0.5, "isbn": 3, "preface": 2, "epilogue": 2},
}


def classify(text: str) -> dict:
    t = text.lower()
    n_words = max(1, len(t.split()))
    scores: dict[str, float] = {}
    evidence: dict[str, list[str]] = {}
    for label, cues in LABELS.items():
        s = 0.0
        for cue, w in cues.items():
            hits = len(re.findall(r"\b" + re.escape(cue), t))
            if hits:
                s += w * (1 + math.log(hits))
                evidence.setdefault(label, []).append(cue)
        scores[label] = s / math.log(n_words + 10)  # damp long documents
    best = max(scores, key=scores.get) if scores else "other"
    if scores.get(best, 0) < 0.8:
        return {"label": "other", "confidence": 0.3, "scores": scores, "evidence": []}
    # softmax over raw scores for a rough confidence
    exps = {k: math.exp(v) for k, v in scores.items()}
    conf = exps[best] / sum(exps.values())
    return {"label": best, "confidence": round(conf, 3),
            "scores": {k: round(v, 3) for k, v in sorted(scores.items(), key=lambda kv: -kv[1])},
            "evidence": evidence.get(best, [])}


class KeywordProvider(Provider):
    name = "keywords"
    description = "Weighted keyword cues; fast and explainable baseline."


class ClassificationEngine(ProcessingEngine):
    info = EngineInfo(
        engine_id="classify",
        name="Document Classification",
        version="0.1.0",
        description="Identify document type: invoice, contract, resume, research paper, letter, form, ...",
        input_types=["pdf", "image", "ebook", "text"],
        output_types=["classification", "document_model"],
        capabilities=["document_classification"],
        default_provider="keywords",
        requires=["ocr"],
    )
    providers = {"keywords": KeywordProvider()}

    async def process(self, ctx: JobContext) -> EngineResult:
        model, dm_art = await ctx.load_document_model()
        result = classify(model.full_text())
        result["provider"] = ctx.provider
        model.classification = result
        new_dm = await ctx.save_document_model(model, depends_on=[dm_art.id])
        art = await ctx.save("understanding/classification.json", result, "classification", depends_on=[new_dm.id])
        ctx.document.doc_type = result["label"]
        return EngineResult(summary={"label": result["label"], "confidence": result["confidence"]},
                            artifact_ids=[new_dm.id, art.id])
