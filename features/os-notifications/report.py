NOTIFICATIONS = ("simple-post", "actions-post", "replace", "dismiss", "away", "in-front")
ACTIVATIONS = ("simple-activation", "actions-activation")
POSTS = {
    "simple": ("hello", 1, "Hello", "From the notification tour"),
    "actions": ("message", 3, "New message", "Reply, or mark it read"),
    "replace": ("counter", 3, "Counter", "Count 1", "Count 2", "Count 3"),
    "dismiss": ("dismissable", 1, "Dismissable", "Dismiss me from the tour"),
    "away": ("away", 1, "While you were away", "Posted from the tour"),
}
def notification_expectation(name):
    tour = name.removesuffix("-activation").removesuffix("-post")
    tag, count, *_ = POSTS[tour]
    return tag, 1 if name == "actions-post" else count



def trace_spec(name):
    tag, count = notification_expectation(name)
    fields = {"tag": tag}
    expected = {("notification", "DEBUG", "posted", ""): count}
    if name == "simple-activation":
        expected[("notification-response", "DEBUG", "handled", "")] = 1
    if name == "actions-activation":
        for action in ("reply", "read", ""):
            expected[("notification-response", "DEBUG", "handled", action)] = 1
    return fields, expected


def privacy(report, os_name):
    logs, missing, leaks, covered, activation_coverage = [], [], [], [], []
    forbidden = {text for _, _, *messages in POSTS.values() for text in messages}
    for name in (*NOTIFICATIONS, *ACTIVATIONS):
        activation = name in ACTIVATIONS
        directory = report.ROOT / name / "home/logs"
        diagnostic = directory / "yard.log"
        if not diagnostic.is_file():
            if not activation or report.read_case(name, os_name)["interaction_status"] != "BLOCKED":
                missing.append(f"{name} yard.log")
            continue
        for path in sorted(directory.glob("yard.log*")):
            rel = path.relative_to(report.ROOT).as_posix()
            logs.append(rel)
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if any(text in line for text in forbidden):
                    leaks.append(f"{rel} line {number}")
        if name == "in-front":
            if report.read_case(name, os_name)["interaction_status"] == "PASS":
                covered.append(name)
            else:
                missing.append(f"{name} suppression")
            continue
        tag, count = notification_expectation(name)
        posts = sum(
            group["name"] == "notification" and group["fields"].get("tag") == tag
            and line is not None and line["message"] == "posted"
            for _, (_, group), line in report.trace_lines(directory / "lifecycle.jsonl")
        )
        if posts >= count and (not activation or report.read_case(name, os_name)["interaction_status"] == "PASS"):
            covered.append(name)
            if activation:
                activation_coverage.append(name)
        elif not activation or report.read_case(name, os_name)["interaction_status"] == "PASS":
            missing.append(f"{name} posted {posts}/{count}")
    coverage = "YARD_LOG=trace coverage: " + (", ".join(covered) or "none") + "."
    omitted = [name for name in ACTIVATIONS if name not in activation_coverage]
    if omitted:
        coverage += " Activation coverage unavailable for " + ", ".join(omitted) + "."
    if leaks:
        return report.add_result("yard.log-privacy", "FAIL", "Notification text found in " + ", ".join(leaks) + ". " + coverage, logs)
    if missing:
        return report.add_result("yard.log-privacy", "BLOCKED", "Missing coverage: " + ", ".join(missing) + ". " + coverage, logs)
    return report.add_result("yard.log-privacy", "PASS", "Posted titles and bodies absent from diagnostic logs. " + coverage, logs)


def rows(report, feature, os_name):
    probe = feature.get("preflight", {}).get(os_name)
    filters = {"notification": {"kind": "show"}}
    return [
        *([report.read_case(probe, os_name)] if probe else []),
        *(report.read_case(name, os_name) for name in NOTIFICATIONS),
        report.trace_check(NOTIFICATIONS[:-1], "notification-trace", feature, os_name, trace_spec, filters),
        *(report.read_case(name, os_name) for name in ACTIVATIONS),
        report.trace_check(ACTIVATIONS, "notification-activation-trace", feature, os_name, trace_spec, filters),
        privacy(report, os_name),
    ]
