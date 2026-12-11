# Pictures for the Bigscreen UI adoption of Remote Settings

Pictures only, for reviewing pull request #24; not part of the app. Delete this branch once it is
merged or closed.

- `pictures/look/SIZE/{before,after}/{page,keys}`: every page and state of the app at 1280x720,
  1920x1080 and 3840x2160, from `0f8da7b` (before) and the pull request's `ui/` (after). `page`:
  the 13 pages `--page` opens; `keys`: the 25 pages and row and button states reached by keys.
  Drawn offscreen with the software renderer by a scratch harness (method in the pull request,
  section 7). Base against base (three runs) and base against branch: every picture identical, no
  differing pixel.
- `pictures/missing-module-1920x1080.png`: the page shown when KDE Bigscreen UI is missing (new).

The earlier `page-switch` and `keys` pictures came from a capture that was not deterministic and
are replaced by `look`.
