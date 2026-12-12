"""One diagnostic ERROR and its two lifecycle representations in one failed job."""

CASE = 'background-jobs-failure-smoke'
TARGET = 'yard_shell::background_jobs'
MESSAGE = 'background job 1 (background_jobs_tour/simulated-failure) failed'
GROUP_FIELDS = {'extension': 'background_jobs_tour', 'operation': 'simulated-failure', 'job': 1}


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
