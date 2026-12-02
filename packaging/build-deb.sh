#!/bin/sh
# Build a Debian package from dist/paiv/ (PyInstaller onedir).
# Run packaging/build.sh first, then packaging/build-deb.sh.
set -eu

cd "$(dirname "$0")/.."
version="${PAIV_VERSION:-0.1.1}"
arch="${PAIV_DEB_ARCH:-$(dpkg --print-architecture)}"
package="paiv_${version}_${arch}"
stage="build/deb/${package}"

if [ ! -x dist/paiv/paiv ] || [ ! -x dist/paiv/paivw ]; then
    echo "build-deb.sh: dist/paiv is missing; run packaging/build.sh first." >&2
    exit 1
fi

rm -rf build/deb
mkdir -p \
    "$stage/usr/lib/paiv" \
    "$stage/usr/bin" \
    "$stage/usr/share/applications" \
    "$stage/usr/share/icons/hicolor/256x256/apps" \
    "$stage/usr/share/doc/paiv" \
    "$stage/DEBIAN"

cp -a dist/paiv/. "$stage/usr/lib/paiv/"
chmod +x "$stage/usr/lib/paiv/paiv" "$stage/usr/lib/paiv/paivw"
ln -s ../lib/paiv/paiv "$stage/usr/bin/paiv"
ln -s ../lib/paiv/paivw "$stage/usr/bin/paivw"

install -m 644 packaging/linux/paiv.desktop "$stage/usr/share/applications/paiv.desktop"
install -m 644 packaging/linux/paiv-setup.desktop "$stage/usr/share/applications/paiv-setup.desktop"
install -m 644 packaging/linux/paiv.png "$stage/usr/share/icons/hicolor/256x256/apps/paiv.png"
install -m 644 README.md README.es.md "$stage/usr/share/doc/paiv/"

cat > "$stage/DEBIAN/control" <<EOF
Package: paiv
Version: ${version}
Section: utils
Priority: optional
Architecture: ${arch}
Maintainer: ttsimonerd <ttsimonerd@users.noreply.github.com>
Installed-Size: $(du -sk "$stage" | cut -f1)
Depends: libc6 (>= 2.35), libstdc++6, libgl1, libx11-6, libxcb1, libxcb-cursor0, libxkbcommon0, libxkbcommon-x11-0, libfontconfig1, libdbus-1-3
Homepage: https://github.com/ttsimonerd/paiv
Description: Local, private AI screen assistant
 paiv is a tray-first screen assistant that sends screenshots only to a local
 Ollama server. It includes region capture, streaming answers, follow-ups and
 a configurable token budget. No account, cloud, telemetry or saved history.
EOF

cat > "$stage/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
    echo "paiv installed. Run 'paiv setup' once as your desktop user."
fi
EOF
chmod 755 "$stage/DEBIAN/postinst"

dpkg-deb --root-owner-group --build "$stage" "dist/${package}.deb"
(cd dist && sha256sum "${package}.deb" > "${package}.deb.sha256")

echo
echo "Built:"
echo "  dist/${package}.deb"
echo "  dist/${package}.deb.sha256"
