# S47 `tours-sidebar` runner coverage

YARD pin: `2d96c37a703fb4339f7e316d59837412872a71be`.

## Cases (Linux and Windows)

| Case | Setup | Native AT-SPI / UIA and lifecycle trace checks |
|---|---|---|
| `tours-sidebar-fresh` | Fresh `yard dev`, no tour variable | Activity Bar exposes selected `Tours` icon; left side bar group `Tours`, list `Tours`, and `Search tours` input are shown with no selected row; root hint `"Choose a tour in the Tours side bar"` sits in the body right of the side bar; Title Bar shows `"yard"` as plain text and `Toggle Left Side Bar`; no `Pages` tab list or page tabs exist; trace records `tour-list-view` and no `tour-open` or `cache-tour-init`. Window closes cleanly via `Ctrl+Shift+W`. |
| `tours-sidebar-open` | Fresh `yard dev`, filter and click `Cache folder` row, then click `Close Cache folder` | Activating the row adds the selected `Cache folder` tab with its `Close Cache folder` button, removes plain `"yard"` title text and the root hint, selects only the `Cache folder` row, and renders `Write sample` in the body. Clicking `Close Cache folder` removes the `Pages` tab list, restores the hint and plain `"yard"` title, and clears row selection. Trace records `tour-list-view`, `tour-open{tour=cache_tour, via=list}`, `page-open`, and `page-close` with `DEBUG "root shown"`. Window closes cleanly via `Ctrl+Shift+W`. |
| `tours-sidebar-enter` | Fresh `yard dev`, filter `Cache folder`, press `Down`, then `Enter` | Before `Enter`, the `Cache folder` row has keyboard focus (`focused=true`, `selected=false`) while root remains shown. Pressing `Enter` opens the selected `Cache folder` tab, marks the row selected and unfocused (no focus left inside the `Tours` side bar), and moves keyboard focus to `Write sample` inside the opened page. Trace records `tour-list-view`, `tour-open{tour=cache_tour, via=list}`, and `page-open`. Window closes cleanly via `Ctrl+Shift+W`. |
| `tours-sidebar-variable` | `yard dev` with `CACHE_TOUR=1` | Left side bar starts closed (no `Tours` group, list, or `Search tours` input), `Activity Bar` exposes unselected `Tours` icon, `Title Bar` exposes `Toggle Left Side Bar` and selected `Cache folder` tab with `Close Cache folder`, and plain `"yard"` title and root hint are absent. Trace records `tour-open{tour=cache_tour, via=variable}` and `page-open`, with no `tour-list-view`. Window closes cleanly via `Ctrl+Shift+W`. |
| `tours-sidebar-vi` | Fresh `yard dev` seeded to `en`, switched to `vi` at runtime via `settings.json`, then restored to `en` | After switching to `vi`, Activity Bar icon (`selected=true`), left side bar group, and Tours list all update live to `"Các chuyến tham quan"`, search updates to `"Tìm chuyến tham quan"`, toggle updates to `"Bật/tắt thanh bên trái"`, root hint updates to `"Chọn một chuyến tham quan trong thanh bên Chuyến tham quan"`, plain `"yard"` stays in `"Thanh tiêu đề"` with no `Các trang` tab list, and stale English `"Tours"` / hint strings are absent. Restoring `en` returns `"Tours"` and removes stale Vietnamese strings. Trace records live `locale-apply` events and `tour-list-view`. Window closes cleanly via `Ctrl+Shift+W`. |

## Boundaries

- Local `test_checks.py` unit tests exercise positive and negative native trees and lifecycle traces for both Linux AT-SPI and Windows UIA role mappings; real desktop evidence requires running the Linux and Windows workflow runners.
- Hovering the `Tours` Activity Bar icon to inspect painted tooltip styling and visual side-bar row highlight aesthetics remain hand-test checks on desktop builds.
