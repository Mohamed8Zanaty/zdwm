.PHONY: all build check test x11 install uninstall
all: build
build:
	python3 -B -m zdwm.install --build-only
check:
	python3 -m compileall -q zdwm scripts tests
	python3 -m unittest discover -s tests -v
	ruff check zdwm scripts tests bin/zdwm bin/zdwm-files emerald-install.py
	shellcheck bin/zdwm-zathura install.sh uninstall.sh scripts/*.sh tests/*.sh config/emerald-midnight/bin/*
	desktop-file-validate assets/*.desktop
	cargo test --manifest-path zdwmd/Cargo.toml --release --locked --quiet
	cargo test --manifest-path zdown/Cargo.toml --release --locked --quiet
test: check
	tests/install.sh </dev/null
x11:
	tests/x11.sh
install:
	./install.sh
uninstall:
	./uninstall.sh
