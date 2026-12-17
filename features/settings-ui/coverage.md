# settings-ui runner coverage

YARD `17a31c1dd2f6bd63839c20a5e73fb454c178ac10`.

Both Linux and Windows open the Settings page with Ctrl+comma and require its native pane and focused search. The existing cases retain tour-section controls, switch/choice/text persistence, Sort keyboard acceptance and popup focus restoration, invalid-number refusal, reset isolation, external file reload, schema generation, schema-link preservation, and built-in theme/font/density/proxy checks. OCR reads the page rather than the former modal crop. Advanced now exposes its nested Flag control; file-reload writes a synthetic external file directly and verifies the rendered value and Reset.

A person still checks the associated desktop JSON editor and completion UI (completion remains BLOCKED after its schema checks), responsive layout, list/map add/edit/remove/reorder, duplicate-key refusal, equal-to-default overrides, optional On/Off/Follow system, repair confirmation and isolation, extension descriptions, and spoken help/errors/announcements. The former Advanced file-edit link no longer exists because that shape is editable in the page.
