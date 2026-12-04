from dataclasses import dataclass

from protocol import fields, text


@dataclass(frozen=True)
class CueDefinition:
    id: str
    kind: str
    text: str

    @classmethod
    def parse(cls, payload):
        fields(payload, ('id', 'kind', 'text'))
        return cls(text(payload['id'], 'cue id'), text(payload['kind'], 'cue kind'),
                   text(payload['text'], 'cue text', 512))

    def wire(self):
        return {'id': self.id, 'kind': self.kind, 'text': self.text}
