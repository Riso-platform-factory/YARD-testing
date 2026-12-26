"""Summarize form-controls (#56) toggles, radios, text fields, number fields, sliders, and privacy checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "fc-inactive": "Unset FORM_CONTROLS_TOUR left the tour card absent.",
        "fc-toggles-and-disabled": "Checkbox (unchecked/checked/indeterminate), Switch label click, keyboard focus ring and Space/Enter activation, and disabled controls all behaved as specified.",
        "fc-radios": "Verified RadioGroup Tab entry with and without a checked option, arrow wrapping past disabled options, and Space selection. Tab entered View on List, Right selected Grid, Left reselected List, and Tab reached Name. Grid stayed selected and disabled in Disabled view.",
        "fc-text-fields-and-privacy": "TextField error toggle, Password masking and copy refusal, Code 6-grapheme max_length limit, read-only/disabled modes, and log privacy verified.",
        "fc-number-fields": "NumberField Up/Down/PageUp/PageDown stepping, min/max clamping with disabled stepper buttons, wheel ignore, commit/revert/clamp rules, decimal precision (1.3), and log privacy verified.",
        "fc-number-typed-stepping": "Uncommitted typed-number stepping via native increment and Up verified numeric and shown values, rounding/clamping, typed-number button availability, exact Changed counts and no step commit groups.",
        "fc-sliders": "Slider Right/Left/PageUp/PageDown/Home/End/Space keys, rightward thumb drag and stable value after release, track drag past end, visual thumb change, and Disabled slider verified.",
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
