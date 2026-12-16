# accessibility runner coverage

YARD `97a8ae7fcf583f1bf495ca2fad5f5b52c74633e5`.

Linux adds text-editable against the real accessibility tour Name input. The case runs on Xvfb with xfwm4 in a fresh dbus-run-session and an enabled AT-SPI bus. It checks a11y-tour-init; GetInterfaces must include Text and EditableText. After keyboard typing yard, GetText is yard and GetCaretOffset is 4. A keyboard-created selection is replaced by SetSelection(0,1,3); GetSelection is (1,3) and caret 3. InsertText(3,'X',1) yields yarXd. Keyboard select-all/copy and xclip independently read the application model, and screenshot OCR checks yarXd. The driver records observed values in JSON. Fixture content is forbidden in application logs, including shutdown logs. Existing tree/dialog/set-value/palette/dump checks remain on both systems; this new Text/EditableText case is Linux only.

A person still checks Orca, Narrator and VoiceOver speech on installed products, Settings help/error descriptions and once-only announcements, palette highlight announcements, Unicode grapheme offsets, IME and masked-input privacy. Native interface exposure alone does not certify spoken behavior. Existing adapter failures remain failures; this pin requires fresh runner evidence.
