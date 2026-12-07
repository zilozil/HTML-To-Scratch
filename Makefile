PYTHON ?= python3
BINDIR ?= /usr/local/bin

.PHONY: test install uninstall examples clean

test:
	$(PYTHON) -m unittest discover tests -v

install: uninstall
	install -m 0755 bin/html2scratch $(DESTDIR)$(BINDIR)/html2scratch

uninstall:
	rm -f $(DESTDIR)$(BINDIR)/html2scratch

examples:
	@mkdir -p build
	$(PYTHON) bin/html2scratch examples/dom.html -o build/dom.sb3
	$(PYTHON) bin/html2scratch examples/canvas-game.html -o build/canvas-game.sb3
	$(PYTHON) bin/html2scratch examples/platformer.html -o build/platformer.sb3
	$(PYTHON) bin/html2scratch examples/three-d.html -o build/three-d.sb3
	@echo "Examples written to build/ - open them in Scratch or TurboWarp."

clean:
	rm -rf build
	find . -name __pycache__ -type d -exec rm -rf {} +
