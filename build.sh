#!/bin/sh
# Bundles src/main.js + three.js into a single app.js (needs Node.js).
#   npm install        (once)
#   ./build.sh
npx esbuild src/main.js --bundle --format=esm --minify --target=es2020 --outfile=app.js
