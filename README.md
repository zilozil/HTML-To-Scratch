# html2scratch — HTML to Scratch (.sb3) converter for Linux

`html2scratch` converts an HTML page into a real, runnable **Scratch 3
project (`.sb3`)**. Everything on the page — text, boxes, borders, buttons,
canvas drawings, 3D wireframes — is rendered **entirely with the Pen
extension**: one sprite, one blank costume, zero image assets. It also has a
**3D game mode** that is **auto-detected** from the page source.

Written in pure Python 3 standard library. No dependencies. Works on any
Linux distribution with Python 3.8+.

## Install

```sh
git clone https://github.com/zilozil/HTML-To-Scratch.git
cd HTML-To-Scratch
sudo make install        # installs html2scratch to /usr/local/bin
```

Or run it directly without installing:

```sh
python3 bin/html2scratch page.html
```

Step-by-step instructions with troubleshooting are in
[INSTRUCTIONS.md](INSTRUCTIONS.md).

## Usage

```sh
html2scratch page.html                 # writes page.sb3
html2scratch page.html -o game.sb3     # choose output
html2scratch page.html --mode 2d       # force 2D (default: auto-detect 3D)
html2scratch page.html --mode 3d       # force 3D
html2scratch page.html --width 480     # assumed page width in CSS px
html2scratch page.html --report        # print a JSON conversion report
html2scratch page.html --validate-only # build + validate, no file written
```

Open the resulting `.sb3` in the [Scratch editor](https://scratch.mit.edu/projects/editor/)
or, **recommended for performance**, in [TurboWarp](https://turbowarp.org/) —
its compiler makes pen-heavy projects dramatically faster. Press the green
flag to run the page.

## How it works

The converter parses the HTML/CSS, computes a real box layout (block flow,
inline text with word wrap, flex rows, absolute positioning), then flattens
the page into a draw list that a set of Scratch custom blocks repaints with
pen strokes. Your page's JavaScript is compiled from a practical subset into
Scratch custom blocks wired to that runtime — no interpreter overhead, the
logic *is* Scratch blocks.

### What runs (JS subset)

- `var`/`let`/`const`, numbers, strings, booleans, arithmetic, comparisons,
  `&&`/`||`/`!`, ternary (approximated), `+=`, `++`/`--`
- `function` declarations and calls (side effects only — return values are
  not supported and are skipped with a warning), anonymous function
  expressions as callbacks
- `if`/`else`, `for`, `while`, `do...while`
- `document.getElementById('id')` / `querySelector('#id', '.class', tag)`
- DOM writes: `el.textContent = ...`, `el.innerHTML = ...`,
  `el.style.background`, `el.style.backgroundColor`, `el.style.color`,
  `el.style.display = 'none'`
- HTML attributes: `onclick="..."` / `onmousedown="..."`
- Canvas 2D: `fillRect`, `clearRect`, `beginPath`, `moveTo`, `lineTo`,
  `closePath`, `arc`, `stroke`, `fill`, `fillText`, `fillStyle`,
  `strokeStyle`, `lineWidth`, `font` (size), `translate`, `rotate`
- `requestAnimationFrame(fn)` → proper Scratch frame loop
- `addEventListener` for `click`/`mousedown` (pen hit-testing on rendered
  element regions) and `keydown` (arrow keys, space, enter, letters)
- `Math.floor/ceil/round/abs/sqrt/sin/cos/tan/pow/min/max` (angles in
  radians, as in JS), `alert()` → speech bubble

Anything outside the subset is skipped with a warning — conversion never
fails because of script it can't understand.

### 3D game mode (auto-detected)

Pages using WebGL, three.js, Babylon.js, or `Float32Array` vertex buffers are
detected automatically (score-based; force with `--mode`). Geometry
constructors (`BoxGeometry`, `SphereGeometry`, `ConeGeometry`,
`CylinderGeometry`, `TorusGeometry`, `PlaneGeometry`,
`Icosahedron/Octahedron/TetrahedronGeometry`) and raw triangle buffers are
extracted into wireframe meshes, normalized to fit the stage, and rendered
with the pen each frame.

Controls once running: **arrow keys** orbit, **z/x** zoom, **space** toggles
auto-spin, **mouse drag** orbits.

## Performance

- One redraw list per page; only invalidated frames repaint (`DIRTY` flag)
- Static page content is drawn once per redraw, not per element sprite
- Warped custom blocks avoid scheduler overhead
- 3D wireframes are capped at 800 verts / 500 edges per scene
- Best results: **TurboWarp with its compiler enabled**

## Examples

| File | Demonstrates |
|---|---|
| `examples/dom.html` | DOM page, CSS styling, `onclick`, live text + style updates |
| `examples/canvas-game.html` | 2D canvas game: rAF loop, keyboard input, paths, collisions |
| `examples/platformer.html` | 2D platformer: gravity, jumping, platforms, collectible coins, win state |
| `examples/three-d.html` | three.js meshes, auto-detected 3D mode with orbit controls |

```sh
make examples   # converts all three into build/
```

## Tests

```sh
make test       # or: python3 -m unittest discover tests
```

## Known limitations

- Function return values are not supported (functions run for side effects)
- Array/object literals, `save()`/`restore()`/`scale()`, canvas clipping, and
  dynamic (computed) `fillStyle` values are not supported
- Text renders in a built-in 5×7 stroke font (lowercase as small caps)
- 3D mode renders wireframes, not shaded solids
