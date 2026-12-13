# ChatGPT Web tests

Run `node tests/plugins/chatgpt-web/test.mjs 1.2.0` in this repository to
check local export search, the archive reader and the app-only page declaration. The same runner
accepts 1.0.0, 1.0.1 and 1.0.2 for the published packages.

For desktop integration, build and verify a local signed distribution. In a
prepared Ash checkout set `ASH_CHATGPT_WEB_DISTRIBUTION` to the distribution
directory and `ASH_CHATGPT_WEB_TRUSTED_ROOT` to its test root JSON. Run
`pnpm run smoketest-no-compile test/smoke/areas/sessions/chatgpt-web-marketplace.spec.ts --workers=1`.
The test intercepts HTTPS in its isolated Electron profile. It installs the
unmodified package and exercises consent, website updates, sending, stopping
sync and uninstalling without a ChatGPT account.
