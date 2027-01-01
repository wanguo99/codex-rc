#!/usr/bin/env bash
# Private scratch for the offline Rust tools. Source this before mktemp.
rust_scratch_parent=${RUST_TMPDIR:-${TMPDIR:-}}
if [[ -z $rust_scratch_parent || $rust_scratch_parent == /tmp || $rust_scratch_parent == /tmp/* ]]; then
  if [[ -d /builder/RAN && -w /builder/RAN ]]; then
    rust_scratch_parent=/builder/RAN
  else
    rust_scratch_parent="$PWD/.local"
    mkdir -p "$rust_scratch_parent"
  fi
fi
rust_scratch_parent=$(realpath -e -- "$rust_scratch_parent")
[[ -d $rust_scratch_parent && -w $rust_scratch_parent && $rust_scratch_parent != /tmp && $rust_scratch_parent != /tmp/* ]] ||
  { echo 'Set RUST_TMPDIR to a writable scratch directory outside /tmp.' >&2; exit 2; }
export TMPDIR="$rust_scratch_parent" TEMP="$rust_scratch_parent" TMP="$rust_scratch_parent"
unset rust_scratch_parent
