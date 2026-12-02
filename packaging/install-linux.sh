#!/bin/sh
# Install the extracted Linux release into the user's home directory.
# No root, no system packages, and no persistent app data are touched.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
prefix="${PAIV_INSTALL_DIR:-$HOME/.local/share/paiv}"
bindir="${PAIV_BIN_DIR:-$HOME/.local/bin}"

if [ ! -x "$here/paiv/paiv" ]; then
    echo "install.sh: paiv/paiv was not found next to this script." >&2
    echo "Extract the whole release tarball and run ./install.sh from its root." >&2
    exit 1
fi

case "$prefix" in
    ""|"/"|"$HOME")
        echo "install.sh: refusing to install into '$prefix'." >&2
        exit 1
        ;;
esac

for link in paiv paivw; do
    if [ -e "$bindir/$link" ] && [ ! -L "$bindir/$link" ]; then
        echo "install.sh: $bindir/$link already exists and is not a symlink." >&2
        echo "Move it away, or set PAIV_BIN_DIR to another directory." >&2
        exit 1
    fi
done

tmp="${prefix}.new.$$"
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
rm -rf "$tmp"
mkdir -p "$(dirname "$prefix")" "$bindir"
cp -a "$here/paiv" "$tmp"
chmod +x "$tmp/paiv" "$tmp/paivw"
rm -rf "$prefix"
mv "$tmp" "$prefix"
trap - EXIT HUP INT TERM

ln -sfn "$prefix/paiv" "$bindir/paiv"
ln -sfn "$prefix/paivw" "$bindir/paivw"

echo "Installed paiv in $prefix"
echo "Launchers: $bindir/paiv and $bindir/paivw"
case ":$PATH:" in
    *":$bindir:"*) ;;
    *)
        echo
        echo "Add $bindir to PATH to run 'paiv' from anywhere:"
        echo "  export PATH=\"$bindir:\$PATH\""
        ;;
esac
echo
echo "Next: paiv setup"
