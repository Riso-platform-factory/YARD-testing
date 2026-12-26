"""One diagnostic ERROR and its two lifecycle representations in one failed job."""

CASE = 'background-jobs-failure-smoke'
TARGET = 'yard_shell::background_jobs'
MESSAGE = 'background job 1 (background_jobs_tour/simulated-failure) failed'
GROUP_FIELDS = {'extension': 'background_jobs_tour', 'operation': 'simulated-failure', 'job': 1}


def linux_client_shutdown(records):
    """Return allowed line numbers and final close time, after every window closes."""
    opened = 0
    finished = 0
    closing = {}
    closed_windows = set()
    shutdown = False
    last_close = None
    allowed = set()
    for number, record in enumerate(records, 1):
        kind, name = record.get('kind'), record.get('name')
        if kind == 'group-start':
            if name == 'window-open':
                opened += 1
                last_close = None
            elif name == 'window-close':
                closing[record['id']] = record.get('fields', {}).get('window')
            elif name == 'app-shutdown':
                shutdown = True
        elif kind == 'group-end' and record.get('id') in closing:
            window = closing.pop(record['id'])
            if record.get('outcome') == 'success' and isinstance(window, int):
                closed_windows.add(window)
                finished = len(closed_windows)
                if opened and finished == opened and not closing:
                    last_close = record.get('t')
        elif (kind == 'line' and shutdown and last_close is not None
              and finished == opened and not closing
              and record.get('level') == 'ERROR'
              and record.get('target') == 'gpui_platform_linux::linux::x11::client'
              and record.get('message') == 'Unknown connection error'):
            allowed.add(number)
    return allowed, last_close if shutdown and finished == opened and not closing else None


def simulated_job_error(case, target, message, *, fields=None, group=None):
    if case != CASE or target != TARGET or message != MESSAGE:
        return False
    if fields is not None and fields != {}:
        return False
    if group is not None and (group.get('name') != 'job-run' or group.get('fields') != GROUP_FIELDS):
        return False
    return True


class JobFailureTrace:
    def __init__(self, case):
        self.enabled = case == CASE
        self.counts = {'mirror': 0, 'event': 0}
        self.groups = set()
        self.failed_groups = set()

    def observe(self, group, line):
        """Return true only for the first exact representation of each kind."""
        if not self.enabled or not line or group.get('name') != 'job-run' or group.get('fields') != GROUP_FIELDS:
            return False
        if line.get('target') != TARGET:
            return False
        if line.get('level') == 'DEBUG' and line.get('fields') == {'result': 'failed'}:
            self.failed_groups.add(group['id'])
        if line.get('level') != 'ERROR':
            return False
        if simulated_job_error(CASE, TARGET, line.get('message'), fields=line.get('fields'), group=group):
            kind = 'mirror'
        elif line.get('message') == 'background job failed' and line.get('fields') == {'reason': 'failed'}:
            kind = 'event'
        else:
            return False
        self.counts[kind] += 1
        self.groups.add(group['id'])
        return self.counts[kind] == 1

    def problems(self):
        if not self.enabled:
            return []
        problems = [f'Expected exactly one simulated-job lifecycle {kind}; found {count}'
                    for kind, count in self.counts.items() if count != 1]
        if len(self.groups) != 1 or not self.groups.issubset(self.failed_groups):
            problems.append('Simulated-job errors must share one job-run group with result=failed')
        return problems
