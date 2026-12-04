from protocol import Problem
from script.cues import CueDefinition
from script.references import ReportReference, resolve_report_references


class ScriptValidationError(Problem):
    def __init__(self, code, detail):
        super().__init__(422, code, detail)


def check_draft(cues, references):
    if not isinstance(cues, list) or not isinstance(references, list):
        raise ScriptValidationError('bad_draft', 'cues and references must be lists')
    definitions = {}
    for payload in cues:
        cue = CueDefinition.parse(payload)
        if cue.id in definitions:
            raise ScriptValidationError('duplicate_cue', f'duplicate definition {cue.id}')
        if cue.kind not in ('cue', 'report'):
            raise ScriptValidationError('bad_cue_kind', f'unsupported definition kind {cue.kind}')
        definitions[cue.id] = cue
    parsed = [ReportReference.parse(payload) for payload in references]
    try:
        resolved = resolve_report_references(definitions, parsed)
    except ValueError as error:
        raise ScriptValidationError('invalid_reference', str(error)) from error
    return tuple(definitions.values()), resolved
