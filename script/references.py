from dataclasses import dataclass

from protocol import fields, strings


@dataclass(frozen=True)
class ReportReference:
    report: str
    cue: str

    @classmethod
    def parse(cls, payload):
        fields(payload, ('report', 'cue'))
        return cls(*strings(payload, 'report', 'cue'))

    def wire(self):
        return {'report': self.report, 'cue': self.cue}


def resolve_report_references(definitions, references):
    resolved = set()
    for reference in references:
        report = definitions.get(reference.report)
        cue = definitions.get(reference.cue)
        if report is None or report.kind != 'report' or cue is None or cue.kind != 'cue':
            raise ValueError(f'{reference.report} -> {reference.cue} must resolve to a report and cue in this draft')
        if reference in resolved:
            raise ValueError(f'duplicate report reference {reference.report} -> {reference.cue}')
        resolved.add(reference)
    return tuple(references)


def allows_report(references, report, cue):
    return ReportReference(report, cue) in references
