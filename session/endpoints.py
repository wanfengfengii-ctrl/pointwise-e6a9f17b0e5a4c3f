from dataclasses import dataclass

from protocol import Problem, fields, strings


@dataclass(frozen=True)
class EndpointBinding:
    desk: str
    wing: str

    @classmethod
    def parse(cls, payload):
        fields(payload, ('desk', 'wing'))
        desk, wing = strings(payload, 'desk', 'wing')
        if desk == wing:
            raise Problem(422, 'invalid_binding', 'the two endpoints must have distinct names')
        return cls(desk, wing)

    def wire(self):
        return {'desk': self.desk, 'wing': self.wing}

    def endpoint(self, role):
        if role == 'desk':
            return self.desk
        if role == 'wing':
            return self.wing
        raise Problem(422, 'invalid_binding', 'unknown endpoint role')


def check_endpoint_binding(binding, role, endpoint, revision, expected_revision):
    if endpoint != binding.endpoint(role) or revision != expected_revision:
        raise Problem(409, 'binding_mismatch', 'endpoint or loaded revision differs from the issued session')
