#!/bin/bash
set -euo pipefail

project_dir="$(cd "$(dirname "$0")/.." && pwd)"
app_name="Simulateur M&A.app"
destination="$project_dir/$app_name"
build_dir="$(mktemp -d "${TMPDIR:-/tmp}/ma-dashboard.XXXXXX")"
app="$build_dir/$app_name"
backup="$build_dir/previous.app"
resources="$app/Contents/Resources"

cleanup() {
    if [[ -d "$backup" && ! -e "$destination" ]]; then
        if ! mv "$backup" "$destination"; then
            printf 'Impossible de restaurer la version précédente depuis %s\n' "$backup" >&2
            return
        fi
    fi
    rm -rf "$build_dir"
}
trap cleanup EXIT

mkdir -p "$app/Contents/MacOS" "$resources/dashboard"
cp "$project_dir/macos/Info.plist" "$app/Contents/Info.plist"
cp "$project_dir/dashboard.py" "$project_dir/merger.py" "$resources/"
cp "$project_dir/dashboard/"{index.html,dashboard.css,dashboard.js} "$resources/dashboard/"

if [[ -n "${MA_DASHBOARD_PYTHON:-}" ]]; then
    if [[ "$MA_DASHBOARD_PYTHON" != /* || ! -x "$MA_DASHBOARD_PYTHON" ]] ||
        ! "$MA_DASHBOARD_PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
        printf 'Indiquez le chemin absolu d’un Python 3.9 ou plus récent dans MA_DASHBOARD_PYTHON.\n' >&2
        exit 1
    fi
    plutil -insert DashboardPython -string "$MA_DASHBOARD_PYTHON" "$app/Contents/Info.plist"
fi

xcrun swiftc -module-cache-path "$build_dir/module-cache" "$project_dir/macos/MakeIcon.swift" -o "$build_dir/make-icon"
"$build_dir/make-icon" "$resources/MASimulator.icns"

xcrun swiftc -parse-as-library -O -module-cache-path "$build_dir/module-cache" \
    -target "$(uname -m)-apple-macos13.0" -framework AppKit -framework WebKit \
    "$project_dir/macos/Launcher.swift" "$project_dir/macos/PythonInterpreter.swift" \
    -o "$app/Contents/MacOS/MASimulator"
codesign --sign - "$app"
codesign --verify --strict "$app"

if [[ -e "$destination" ]]; then
    mv "$destination" "$backup"
fi
mv "$app" "$destination"
printf '%s\n' "$destination"
