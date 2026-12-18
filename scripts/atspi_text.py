"""Read native static text separately from accessible names and field values."""


def read_atspi_text(node, atspi):
    interface = node.get_text_iface()
    if interface is None:
        return ''
    # GI Accessible.get_text can shadow Text.get_text. Use the explicit Text
    # interface methods and the provider's character count as the end offset.
    count = atspi.Text.get_character_count(interface)
    return atspi.Text.get_text(interface, 0, count) if count else ''


def display_text(row):
    if row.get('name'):
        return row['name']
    if row.get('role') == 'label':
        return row.get('text', '')
    if row.get('role') == 'ControlType.Text':
        return row.get('text', row.get('value', ''))
    return ''
