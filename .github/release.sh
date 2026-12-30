#!/bin/bash
# Publish a prerelease for each package whose version has no tag yet.
# Usage: release.sh <folder with the built packages>
set -euo pipefail

release() {
	local name=$1 folder=$2 files=$3 version tag previous
	shift 3
	version=$(cat "$folder/version")
	tag="$name-v$version"
	if git rev-parse -q --verify "refs/tags/$tag" > /dev/null; then
		echo "$tag is already released"
		return
	fi
	previous=$(git describe --tags --abbrev=0 --match "$name-v*" 2> /dev/null || true)
	if [ -n "$previous" ]; then
		git log --no-merges --format='- %s' "$previous..HEAD" -- "$folder" "$@" > notes.md
	else
		echo "First release from this repository." > notes.md
	fi
	echo "Releasing $tag"
	# shellcheck disable=SC2086
	gh release create "$tag" $files --prerelease --target "$(git rev-parse HEAD)" --title "$name $version" --notes-file notes.md
}

release float_accessories float_accessories "$1/float_accessories*.vescpkg" lib_esp_led_strip_rs lib_ble_client lib_pubmote lib_sdlog lib_ssbms c_libs
release esp_led_strip lib_esp_led_strip "$1/esp_led_strip-*.vescpkg" c_libs
release esp_led_strip_rs lib_esp_led_strip_rs "$1/esp_led_strip_rs-*.vescpkg" c_libs
