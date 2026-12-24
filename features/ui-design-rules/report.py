"""Summarize ui-design-rules (#80) tour card, dev inspector, and Windows close-hover checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "ui-context-menu": "context_menu_tour: start-aligned card <=576px*DPI, title larger than headings and body text, section-heading dividers, framed text fields, 360px narrow-window containment, and One Dark / One Light screenshots verified.",
        "ui-form-controls": "form_controls_tour: start-aligned card <=576px*DPI, title larger than headings and body text, section-heading dividers, framed text fields, 360px narrow-window containment, and One Dark / One Light screenshots verified.",
        "ui-app-menu-bar": "app_menu_bar_tour: start-aligned card <=576px*DPI, title larger than caption, headings, and controls, section-heading dividers, framed text field, 360px narrow-window containment, and One Dark / One Light screenshots verified.",
        "ui-spot-check": "text_area_tour spot check: start-aligned card <=576px*DPI, title larger than section heading and controls, heading divider, framed text area, 360px narrow-window containment, and One Dark / One Light screenshots verified.",
        "ui-dev-inspector": "Ctrl+Alt+I opened and closed the dev inspector. Screenshots and one inspector-toggle DEBUG event per press verified.",
        "ui-windows-close-hover": "Windows drawn Close caption button hover verified in One Light and One Dark against the theme error foreground and error_background colors.",
    }
    for row in cases:
        # Place screenshots first so the report table links them directly.
        pngs = [ref for ref in row["evidence"] if ref.endswith(".png") and not ref.endswith("/failure.png")]
        others = [ref for ref in row["evidence"] if ref not in pngs]
        row["evidence"] = pngs + others
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
