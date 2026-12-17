# Offering the plugin to the BigBlueButton community

Community plugins are separate repositories (named `bbb-plugin-<name>`) that BigBlueButton lists; they
are not merged into BigBlueButton itself. Steps:

1. **Approval.** Get written approval from the organisation that owns this code to publish it under
   LGPL-3.0-or-later.
2. **Clean check.** Run both test suites; `server/tests/test_release.py` fails on any internal name,
   address, e-mail domain or secret-like value in the tree.
3. **Publish** the repository (for example `github.com/<owner>/bbb-plugin-live-minutes`) with the
   `README.md`, `LICENSE`, `COPYING` and a tagged release containing `plugin/dist/bbb30` and
   `plugin/dist/bbb40` (so administrators do not need Node.js) and the server image.
4. **Test on clean servers** - one BigBlueButton 3.0 and one 4.0 - following the README from scratch:
   `install-bbb.sh` must report `101` in its end-to-end check; two people speaking two languages see
   subtitles and translations; "Write minutes now" renders in the panel; after ending the meeting,
   the final minutes appear the next time the room is opened; MD, Word and PDF downloads open.
5. **Ask to be listed.** Open a pull request or issue on the BigBlueButton plugins list
   (<https://github.com/bigbluebutton/plugins>) and announce it on the
   [bigbluebutton-dev](https://groups.google.com/g/bigbluebutton-dev) list with a short description,
   supported versions (3.0, 4.0), the companion-server requirement and a screenshot.

## Notes for reviewers

- The plugin uses only public SDK APIs: `usePluginSettings`, `useUiData` (locale), `useCurrentUser`,
  `useTalkingIndicator`, `getSessionToken`, floating window, generic sidekick content, action bar button,
  options dropdown.
- `requiredSdkVersion` is `~0.0.73` for the 3.0 build and `^0.1.5 || ^1.0.0-beta.1` for 4.0. Do not
  declare a bare pre-release range (`^1.0.0-beta.2`): early BigBlueButton 4.0 betas fail to parse it.
- Authentication reuses bbb-web's own session check through nginx `auth_request`; the companion server
  never sees BigBlueButton cookies or the shared secret (only if the operator configures the API for
  meeting-end detection).
