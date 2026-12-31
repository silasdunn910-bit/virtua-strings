# Security policy

## Supported versions

Only the latest version on the `main` branch gets security fixes.

## Reporting a vulnerability

Please don't post security problems in a public issue.

Report them privately instead: open this repository's **Security** tab and choose **Report a vulnerability**.
If that button isn't there, open an issue asking for a private way to get in touch, without any details of the problem.

Please include:

- what the problem is and what it could let someone do
- the steps to reproduce it
- your Windows and Python versions

This is a personal project, so fixes are made on a best-effort basis. Please allow reasonable time for a fix
before sharing details publicly.

## What the app accesses

- **Camera:** frames are processed on your PC and are not uploaded.
- **Network:** the app downloads the hand tracking model from Google if it is missing. `Install.bat` also downloads Python packages.
- **Files:** settings are saved in `%APPDATA%\VirtuaStrings`, and snapshots in `captures\`.
