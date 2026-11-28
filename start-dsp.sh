#!/bin/sh
set -eu
cd "$(dirname "$0")"
config=config/processor-test.yml
if [ -f state/active.yml ]; then
    config=state/active.yml
fi
exec camilladsp -v -a 127.0.0.1 -p 1234 "$config"
