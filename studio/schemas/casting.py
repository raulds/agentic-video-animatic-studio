from pydantic import BaseModel, Field


class VoiceAssignment(BaseModel):
    speaker: str
    voice: str
    reason: str = Field(description="Por que essa voz combina, em uma frase")


class Casting(BaseModel):
    assignments: list[VoiceAssignment]

    def voice_for(self, speaker: str) -> str:
        return next(a.voice for a in self.assignments if a.speaker == speaker)
