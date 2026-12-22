# settings-ui runner coverage

YARD `598c4633433f7e43d6287a330191e018bea1295a`.

Both Linux and Windows open the Settings page with Ctrl+comma and require its native pane and focused search. The existing cases retain tour-section controls, switch/choice/text persistence, Sort keyboard acceptance and popup focus restoration, invalid-number refusal, reset isolation, external file reload, schema generation, schema-link preservation, and built-in theme/font/density/proxy checks. OCR reads the page rather than the former modal crop. Advanced now exposes its nested Flag control; file-reload writes a synthetic external file directly and verifies the rendered value and Reset.

A person still checks the associated desktop JSON editor and completion UI (completion remains BLOCKED after its schema checks), responsive layout, list/map add/edit/remove/reorder, duplicate-key refusal, equal-to-default overrides, optional On/Off/Follow system, repair confirmation and isolation, extension descriptions, and spoken help/errors/announcements. The former Advanced file-edit link no longer exists because that shape is editable in the page.
# S44 runner update

The built-in Theme fields now live on Appearance, so both runners select that page. Application settings retain their titled page under the product group; their field selectors are unchanged. Shared open evidence requires the General breadcrumb before navigation.


S45 runner update, YARD `598c4633433f7e43d6287a330191e018bea1295a`:

- Description registration may already exist; require its INFO span, then independently verify schema output.

## Round 19: described enum variants

The sample settings tour's SortOrder has no variant doc comments. Its generated
schema is a flat string enum in name/date order, not a oneOf with described
variants. The built-in sections in saved runner schemas likewise expose no
oneOf. Existing dropdown checks remain valid, but they do not certify the
new described-variant dropdown or its changing description line. A sample
setting exposing that schema is needed before a desktop case can cover it.
