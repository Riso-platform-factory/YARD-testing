# images runner coverage

YARD `ff53b6a70af61b59ecd09a220bc3e30fbfe61d2f`; `IMAGES_TOUR`; target `images_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `images-sources-smoke` (`sources`): [{"trace": {"group": "image-load", "fields": {"result": "loaded"}}}]
- `images-avatars-smoke` (`avatars`): startup observation only; no interaction is certified.
- `images-remote-smoke` (`remote`): [{"trace": {"group": "image-load", "fields": {"result": "loaded"}}}, {"click": "Reload"}, {"trace": {"group": "image-load", "fields": {"result": "cached"}}}, {"click": "Go offline"}, {"click": "Reload"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `images-sources-smoke` (`sources`): [{"trace": {"group": "image-load", "fields": {"result": "loaded"}}}]
- `images-avatars-smoke` (`avatars`): startup observation only; no interaction is certified.
- `images-remote-smoke` (`remote`): [{"trace": {"group": "image-load", "fields": {"result": "loaded"}}}, {"click": "Reload"}, {"trace": {"group": "image-load", "fields": {"result": "cached"}}}, {"click": "Go offline"}, {"click": "Reload"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `sources` | Look at each image in One Dark and One Light and with a larger UI font. | One image each from bytes, a file, and an asset; the same picture with `Contain` and `Cover` side by side; a broken image and a missing file each show the fallback (a muted image icon) at the same size as the others. `image-load{source}` and `image-decode{width, height}` groups, each load ending in a `debug` line with its `result`; no path or asset name in the log. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `avatars` | Look at the avatars. | Avatars with a photo, with initials from Vietnamese, CJK, and emoji names, with the `Person` icon for an empty name, in `Small`, `Medium`, and `Large`; an avatar whose image fails shows its initials. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `remote` | Look at the images as they arrive; press "Reload"; press "Go offline", then "Reload". | A slow image shows its placeholder first; a good one loads; a wrong content type, a body over the size limit, and a redirect that ends on plain HTTP each show the fallback with `result=refused`, an `info` naming the reason. "Reload" serves from the cache (`result=cached`). Offline, cached images still show and an image never loaded shows the fallback. No URL, host, or path in any `image-*` line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| Accessibility (with `sources` and `avatars`) | Read the tree with VoiceOver (macOS), Accessibility Insights (Windows), or Accerciser (Linux). | Described images are `Image` nodes with their alt text, in every state; decorative ones are absent; avatars carry the person's name. | Hand: roles, properties and announcements remain |
