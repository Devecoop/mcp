#!/bin/sh
set -eu

# The server reads the index from a Docker volume, so a fresh volume is empty.
# Build it from the mounted wiki clone before the first HTTP start.
if { [ "$#" -eq 0 ] || [ "$1" = "serve" ]; } && [ ! -f "$WIKI_INDEX_PATH" ]; then
    echo "Index not found at $WIKI_INDEX_PATH; building it from $WIKI_PATH" >&2
    devecoop-mcp index
fi

exec devecoop-mcp "$@"
