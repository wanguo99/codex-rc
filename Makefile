.PHONY: builder test build package update
builder:
	bash scripts/build-image.sh

test build package update: builder
	bash scripts/container-build.sh $@
