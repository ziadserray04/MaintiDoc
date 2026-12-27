"""Sortie structurée de l'agent (consigne L3). Aucun champ de confiance inventé par le modèle."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CitationRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: str
    page: int = Field(ge=1)
    element_id: str


class TicketDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    equipment_id: str
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=3, max_length=2000)


class AgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["answered", "needs_clarification", "abstained", "ticket_proposed"]
    answer: str
    citations: list[CitationRef] = Field(default_factory=list)
    tool_sources: list[str] = Field(default_factory=list)          # ex. « get_equipment_history(HN-S6-01) »
    uncertainties: list[str] = Field(default_factory=list)
    clarification_question: str | None = None
    proposed_action: TicketDraft | None = None
    photo_observations: list[str] = Field(default_factory=list)    # ressemblance visuelle : jamais un diagnostic
    hypotheses: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _coherence(self):
        if self.status == "needs_clarification" and not self.clarification_question:
            raise ValueError("needs_clarification exige une question de précision")
        if self.status == "ticket_proposed" and self.proposed_action is None:
            raise ValueError("ticket_proposed exige proposed_action")
        if self.status != "ticket_proposed" and self.proposed_action is not None:
            raise ValueError("proposed_action n'est autorisé qu'avec ticket_proposed")
        if self.status == "answered" and not (self.citations or self.tool_sources):
            raise ValueError("answered exige au moins une citation ou une source d'outil")
        return self
