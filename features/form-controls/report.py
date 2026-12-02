"""Summarize form-controls (#56) toggles, radios, text fields, number fields, sliders, and privacy checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "fc-inactive": "Unset FORM_CONTROLS_TOUR left the tour card absent.",
        "fc-toggles-and-disabled": "Checkbox (unchecked/checked/indeterminate), Switch label click, keyboard focus ring and Space/Enter activation, and disabled controls all behaved as specified.",
        "fc-radios": "RadioGroup Tab entry (checked vs none-checked), four-arrow wrapping skipping disabled options, and Space selection verified via native states.",
        "fc-text-fields-and-privacy": "TextField error toggle, Password masking and copy refusal, Code 6-grapheme max_length limit, read-only/disabled modes, and log privacy verified.",
        "fc-number-fields": (
            "NumberField Up/Down/PageUp/PageDown stepping, min/max clamping with disabled stepper buttons "
            "(verified via opacity pixel diff and click refusal; known limit: accesskit_atspi_common 0.19.1 always sets Enabled|Sensitive on Role::Button), "
            "wheel ignore, commit/revert/clamp rules, decimal precision (1.3), and log privacy verified."
            if os_name == "linux"
            else "NumberField Up/Down/PageUp/PageDown stepping, min/max clamping with disabled stepper buttons, wheel ignore, commit/revert/clamp rules, decimal precision (1.3), and log privacy verified."
        ),
        "fc-sliders": "Slider Right/Left/PageUp/PageDown/Home/End/Space keys, track drag past end, visual thumb change, and Disabled slider verified.",
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
