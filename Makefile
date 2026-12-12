# Optional shortcuts. Every target runs one command from the README, so the
# project works the same without make (for example on Windows).
#   make          compute, render and check
#   make compute  run the notebooks       make render  build PDF, Word and HTML
#   make preview  live preview            make check   check the document
#   make edit     open marimo             make test    run the tests

.NOTPARALLEL:
.PHONY: all compute render preview check edit test

all: compute render check

compute: ; uv run doc-compute
render: ; uv run quarto render document
preview: ; uv run quarto preview document
check: ; uv run doc-check
edit: ; uv run marimo edit notebooks
test: ; uv run pytest
