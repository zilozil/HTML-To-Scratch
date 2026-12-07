# Instructions — from HTML file to running Scratch project

A step-by-step guide for `html2scratch` on Linux. Everything below uses only
the terminal and a browser — no installs beyond Python.

## 1. Get the tool

```sh
git clone https://github.com/zilozil/HTML-To-Scratch.git
cd HTML-To-Scratch
```

Requirements: **Python 3.8 or newer** (check with `python3 --version`).
There are no pip dependencies.

Optional — install the `html2scratch` command system-wide:

```sh
sudo make install          # copies bin/html2scratch to /usr/local/bin
```

To remove it again later: `sudo make uninstall`.

## 2. Convert an HTML file

Basic conversion (creates `page.sb3` next to your file):

```sh
python3 bin/html2scratch page.html
# or, if installed:
html2scratch page.html
```

Useful options:

```sh
html2scratch page.html -o mygame.sb3    # choose the output name
html2scratch page.html --mode 2d        # never use 3D mode
html2scratch page.html --mode 3d        # always use 3D mode
html2scratch page.html --width 480      # assumed page width in CSS px
html2scratch page.html --report         # JSON report of what was converted
html2scratch page.html --validate-only  # check conversion, write no file
```

You will see a one-line summary, for example:

```
mode=2d  elements=8  primitives=13  blocks=820  click=1  keys=-
```

- `mode` — `2d` or `3d` (3D is picked automatically when the page looks like
  a 3D/WebGL/three.js page)
- `blocks` — how many Scratch blocks were generated
- `click` / `keys` — detected click regions and key handlers

If warnings are printed, read them: they list page features that were skipped
(unsupported JS, dynamic colors, ...). Conversion still succeeds.

## 3. Open the project and run it

1. Download the [Scratch desktop app](https://scratch.mit.edu/download/) or
   open the [Scratch editor](https://scratch.mit.edu/projects/editor/) in a
   browser.
2. **File → Load from your computer** and pick the generated `.sb3` file.
3. Click the **green flag**. Your page appears, drawn with the pen.

**Recommended: TurboWarp** — open <https://turbowarp.org>, click
**File → Load from your computer**, and load the same `.sb3`. TurboWarp's
compiler runs pen-heavy projects much faster than the Scratch editor. Enable
"Turbo mode" (⚡) for best results.

## 4. Try the included examples

Convert all examples at once:

```sh
make examples        # converts examples/ into build/
```

Or convert each one individually in the terminal:

```sh
mkdir -p build
python3 bin/html2scratch examples/dom.html -o build/dom.sb3
python3 bin/html2scratch examples/canvas-game.html -o build/canvas-game.sb3
python3 bin/html2scratch examples/platformer.html -o build/platformer.sb3
python3 bin/html2scratch examples/three-d.html -o build/three-d.sb3
```

(If you ran `sudo make install`, you can drop the `python3 bin/` prefix:
`html2scratch examples/platformer.html -o build/platformer.sb3`.)

Then load the `.sb3` files as described in step 3 and press the green flag.

| File | What you should see |
|---|---|
| `build/dom.sb3` | A dark page with a heading; click **Click me** and the counter text updates live |
| `build/canvas-game.sb3` | A pong game; **up/down arrows** move your paddle, the ball bounces and the score updates |
| `build/platformer.sb3` | **Pen Jumper** platformer; **left/right arrows** move, **space** jumps, collect all 3 coins to win |
| `build/three-d.sb3` | A spinning 3D wireframe; **arrows** orbit, **z/x** zoom, **space** toggles auto-spin, **mouse drag** orbits |

## 5. Write pages that convert well

- Put scripts inline in `<script>` tags (external `src` files are not read).
- Use `id="..."` on elements you want to update, then
  `document.getElementById('id').textContent = '...'`.
- Draw on a `<canvas>` with the standard 2D context (`fillRect`, `beginPath`,
  `moveTo/lineTo`, `arc`, `stroke`, `fill`, `fillText`).
- Start your game loop with `requestAnimationFrame(frame)`.
- Handle input with `document.addEventListener('keydown', ...)`, or put
  `onclick="go()"` on buttons/divs.
- For 3D, use three.js-style code (`new THREE.BoxGeometry(...)`,
  `new THREE.Mesh(...)`, `renderer`, `scene`, `camera` in the source) —
  it is auto-detected and turned into a wireframe scene.

See `examples/*.html` for working templates of each style.

## 6. Check that everything converted

```sh
python3 -m unittest discover tests   # run the test suite
html2scratch page.html --report      # inspect what was detected
```

The report shows detected `js_functions`, `frame_functions`,
`click_handlers`, `key_handlers`, and any `warnings`. For 3D pages it also
shows the detection score/reasons and extracted mesh size.

## 7. Troubleshooting

| Problem | Fix |
|---|---|
| `python3: command not found` | Install Python: `sudo apt install python3` (Debian/Ubuntu) or your distro equivalent |
| Page appears but nothing moves | The JS used features outside the supported subset — rerun with `--report` and read the warnings |
| Slow in the Scratch editor | Open the project in TurboWarp and enable Turbo mode |
| 3D page loaded as 2D | Force it: `html2scratch page.html --mode 3d` |
| Buttons don't react | The element needs `onclick`/`onmousedown`, or an `addEventListener('click', ...)` on an element that is visible on the page |
| `permission denied` on install | Use `sudo make install`, or just run `python3 bin/html2scratch` directly |

## 8. Uninstall

```sh
sudo make uninstall
```

(Generated `.sb3` files are ordinary files — delete them whenever you like.)
