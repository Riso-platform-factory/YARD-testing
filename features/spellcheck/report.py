"""Report real Linux Hunspell coverage and the Windows smoke subset."""

LINUX_NOTES = {
    'spellcheck-fields-linux': (
        ' Linux Hunspell check: AT-SPI status lines (en/vi available, Password Off), '
        'warning-coloured underlines on/off, discover/load-once/check trace, privacy, and diagnostic log. '
        'See coverage.md for remaining hand tests.'
    ),
    'spellcheck-fields-no-dictionaries-linux': (
        ' Linux no-dictionary check: AT-SPI unavailable (dictionary missing) status lines, '
        'NoLanguage INFO trace with zero spellcheck-load, privacy, and diagnostic log. '
        'See coverage.md for remaining hand tests.'
    ),
    'spellcheck-menu-smoke': (
        ' Linux spelling menu check: keyboard menu on misspelled word with AT-SPI suggestions before '
        'Ignore and Learn in this app, discover/load-once/check/suggest trace, privacy, and diagnostic log. '
        'See coverage.md for remaining hand tests.'
    ),
}

WINDOWS_NOTE = (
    ' Smoke subset only: card title, init group, configured actions/results, '
    'feature privacy fields, and diagnostic log. See coverage.md for remaining hand tests.'
)


def rows(report, feature, os_name):
    rows = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in rows:
        if os_name == 'linux':
            row['detail'] += LINUX_NOTES.get(row['case'], WINDOWS_NOTE)
        else:
            row['detail'] += WINDOWS_NOTE
    return rows
