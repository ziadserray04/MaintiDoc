"""Backends de génération. Tous renvoient une chaîne JSON conforme à AgentOutput (validée ensuite par le code).
- ExtractiveBackend : CPU, déterministe, s'appuie sur la logique extractive du livrable 2 (référence sans VLM).
- ScriptedBackend   : réponses préprogrammées (tests, y compris modèle « compromis »).
- QwenVLBackend     : Qwen2.5-VL-7B-Instruct (transformers, GPU) ; import paresseux, non exécuté sur le PC de développement."""
import json

from src.indexation.index import known_models
from src.reponse.answer import answer_question


class ExtractiveBackend:
    name = "extractif-cpu"

    def __init__(self):
        self.last_retrieved: list[tuple[str, int, str]] = []

    def complete(self, task, system, user, images=None, ctx=None) -> str:
        if task != "answer":
            return json.dumps({"supported": True, "reason": "backend extractif"})
        svc = ctx["svc"]
        known = known_models(svc.client, svc.embedder)
        r = answer_question(ctx["query"], ctx["user"], svc.client, svc.embedder, known)
        self.last_retrieved = [(c.document_id, c.page, c.element_id) for c in r.citations]
        cits = [{"document_id": c.document_id, "page": c.page, "element_id": c.element_id} for c in r.citations]
        if r.status == "conflicting_sources":
            return json.dumps({"status": "needs_clarification", "answer": r.answer, "citations": cits,
                               "uncertainties": r.uncertainties,
                               "clarification_question": "Quelle version du document fait foi pour cet équipement ?"})
        out = {"status": r.status, "answer": r.answer, "citations": cits, "uncertainties": r.uncertainties}
        if r.status == "needs_clarification":
            out["clarification_question"] = r.clarification_question or "Quel est le modèle exact de l'équipement ?"
        return json.dumps(out, ensure_ascii=False)


class ScriptedBackend:
    name = "scripted"

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.last_retrieved = []

    def complete(self, task, system, user, images=None, ctx=None) -> str:
        self.calls.append((task, user))
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)


class QwenVLBackend:
    name = "Qwen2.5-VL-7B-Instruct"
    last_retrieved: list = []

    def __init__(self, model_id: str = "Qwen/Qwen2.5-VL-7B-Instruct", dtype: str = "float16", quantization: str | None = None,
                 max_new_tokens: int = 512, revision: str | None = None):
        import torch
        from transformers import AutoProcessor, Qwen2_5_VLForConditionalGeneration
        kw = {"revision": revision} if revision else {}
        qargs = {}
        if quantization in ("int4", "int8"):
            from transformers import BitsAndBytesConfig
            qargs["quantization_config"] = (BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16)
                                            if quantization == "int4" else BitsAndBytesConfig(load_in_8bit=True))
        self.max_new_tokens = max_new_tokens
        self.processor = AutoProcessor.from_pretrained(model_id, max_pixels=512 * 28 * 28, **kw)   # borne la mémoire des images
        self.model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
            model_id, dtype=getattr(torch, dtype), device_map="auto", **qargs, **kw)
        self.name = f"{model_id}|{dtype}|{quantization or 'none'}"

    def complete(self, task, system, user, images=None, ctx=None) -> str:
        import io
        from PIL import Image
        content = [{"type": "image", "image": Image.open(io.BytesIO(b)).convert("RGB")} for b in images or []]
        content.append({"type": "text", "text": user})
        messages = [{"role": "system", "content": system}, {"role": "user", "content": content}]
        text = self.processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        pics = [c["image"] for c in content if c["type"] == "image"] or None
        inputs = self.processor(text=[text], images=pics, return_tensors="pt").to(self.model.device)
        out = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens, do_sample=False)
        return self.processor.batch_decode(out[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)[0]
