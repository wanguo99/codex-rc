.PHONY: builder test build package update
builder:
	bash scripts/build-image.sh

# Forward only supplied selectors, including explicitly empty values. The wrapper
# checks them before preparing the image and preserves the original output path.
test build package update:
	@set -eu; set -- "$@"; \
	if [ "$${FRONTEND+x}" = x ]; then set -- "$$@" "--frontend=$$FRONTEND"; fi; \
	if [ "$${BACKEND+x}" = x ]; then set -- "$$@" "--backend=$$BACKEND"; fi; \
	PREPARE_BUILDER=1 bash scripts/container-build.sh "$$@"
