PYTHON ?= /usr/bin/python3
export PYTHONDONTWRITEBYTECODE = 1
XVFB = env -u WAYLAND_DISPLAY GDK_BACKEND=x11 GSK_RENDERER=cairo xvfb-run -a -s "-screen 0 1300x850x24"

.PHONY: check lint demo install uninstall
check:
	$(PYTHON) -m unittest tests.test_core tests.test_runtime tests.test_kernel
	$(XVFB) $(PYTHON) -m unittest tests.test_ui

lint:
	bash -n install.sh tools/try-live.sh
	$(PYTHON) -W error -c "import ast,pathlib;[ast.parse(p.read_text()) for p in pathlib.Path('.').rglob('*.py')]"
	$(PYTHON) tools/udev_rules.py | cmp - data/70-lgtech.rules
	rm -rf build/stage && ./install.sh --stage build/stage
	desktop-file-validate build/stage/usr/share/applications/*.desktop
	appstreamcli validate --no-net data/*.metainfo.xml

demo:
	$(PYTHON) -m lgtech --demo

install:
	./install.sh

uninstall:
	./install.sh --uninstall
