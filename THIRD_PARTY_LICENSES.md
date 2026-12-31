# Third-party licenses

The project's own code is MIT licensed (see [LICENSE](LICENSE)). The components below keep their own licenses.

## Downloaded by `Install.bat` (not included in this repository)

| Component | Used for | License | Source |
|---|---|---|---|
| MediaPipe | Hand tracking | Apache-2.0 | https://github.com/google/mediapipe |
| MediaPipe Hand Landmarker model | Hand tracking model, downloaded from Google | See Google's model documentation | https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker |
| PySide6, Shiboken6 and Qt | Desktop interface | LGPL-3.0-only, GPL-2.0-only or GPL-3.0-only (some Qt modules differ) | https://pyside.org |
| opencv-contrib-python | Camera and image processing | Apache-2.0 (its packages also bundle other libraries, including FFmpeg under LGPL-2.1) | https://github.com/opencv/opencv-python |
| NumPy | Array processing | BSD-3-Clause (its packages also bundle other libraries) | https://numpy.org |
| python-sounddevice | Audio output | MIT | https://github.com/spatialaudio/python-sounddevice |
| PortAudio | Audio backend for sounddevice | MIT-style | https://www.portaudio.com |

These packages install further dependencies of their own. To list the licenses of everything in your
installation, run:

```
.venv\Scripts\python.exe -m pip install pip-licenses
.venv\Scripts\pip-licenses.exe
```

## Included in the packaged Windows build

The release zip contains the Python packages above and their dependencies, plus the Python runtime (PSF license).
Their license texts are in the zip's `licenses` folder.

PySide6 and Qt are used under the LGPL-3.0 (see [LGPL-3.0](licenses/LGPL-3.0.txt) and [GPL-3.0](licenses/GPL-3.0.txt)).
They ship as separate, unmodified DLLs in the `_internal\PySide6` folder, so you can replace them with your own
compatible build. Their source code is available from https://code.qt.io and https://download.qt.io.

## Included in this repository

### Lucide / Feather icons

Some icon paths in `aether/ui/icons.py` come from or are based on [Lucide](https://lucide.dev), which includes
work from Feather. Their license text:

```
ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

---

The following Lucide icons are derived from the Feather project:

airplay, alert-circle, alert-octagon, alert-triangle, aperture, arrow-down-circle, arrow-down-left, arrow-down-right, arrow-down, arrow-left-circle, arrow-left, arrow-right-circle, arrow-right, arrow-up-circle, arrow-up-left, arrow-up-right, arrow-up, at-sign, calendar, cast, check, chevron-down, chevron-left, chevron-right, chevron-up, chevrons-down, chevrons-left, chevrons-right, chevrons-up, circle, clipboard, clock, code, columns, command, compass, corner-down-left, corner-down-right, corner-left-down, corner-left-up, corner-right-down, corner-right-up, corner-up-left, corner-up-right, crosshair, database, divide-circle, divide-square, dollar-sign, download, external-link, feather, frown, hash, headphones, help-circle, info, italic, key, layout, life-buoy, link-2, link, loader, lock, log-in, log-out, maximize, meh, minimize, minimize-2, minus-circle, minus-square, minus, monitor, moon, more-horizontal, more-vertical, move, music, navigation-2, navigation, octagon, pause-circle, percent, plus-circle, plus-square, plus, power, radio, rss, search, server, share, shopping-bag, sidebar, smartphone, smile, square, table-2, tablet, target, terminal, trash-2, trash, triangle, tv, type, upload, x-circle, x-octagon, x-square, x, zoom-in, zoom-out

The MIT License (MIT) (for the icons listed above)

Copyright (c) 2013-present Cole Bemis

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

```
