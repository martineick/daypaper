#!/bin/sh
# Builds the current version, publishes it to the update source on GitHub Pages,
# and leaves daypaper.flatpak and daypaper.flatpakref ready for the release.
#
#   build-aux/flatpak/publish.sh OUTPUT-FOLDER [--dry-run]
#
# Needs the signing key in ~/.local/share/daypaper-release/gnupg. Installed copies
# only accept updates signed with that key, so keep a backup of it.
set -eu

id=io.github.martineick.daypaper
url=https://martineick.github.io/daypaper
flathub=https://dl.flathub.org/repo/flathub.flatpakrepo
gnupg=$HOME/.local/share/daypaper-release/gnupg
source=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
out=$(realpath "$1")
site=$out/site

if [ -n "$(git -C "$source" status --porcelain)" ]; then
  echo 'Commit your changes first.' >&2
  exit 1
fi
key=$(gpg --homedir "$gnupg" --list-secret-keys --with-colons | awk -F: '/^fpr/ {print $10; exit}')
[ -n "$key" ] || { echo "No signing key in $gnupg" >&2; exit 1; }
sign="--gpg-sign=$key --gpg-homedir=$gnupg"

# Start from what is published, so that installed copies can move on from it.
rm -rf "$site"
remote=$(git -C "$source" remote get-url origin)
found=0
git -C "$source" ls-remote --exit-code --heads origin gh-pages > /dev/null || found=$?
if [ "$found" = 0 ]; then
  git clone -q --depth 1 --branch gh-pages "$remote" "$site"
  # Git doesn't keep empty folders, which the repository needs.
  mkdir -p "$site/repo/refs/heads" "$site/repo/refs/mirrors" "$site/repo/refs/remotes" \
    "$site/repo/tmp" "$site/repo/state" "$site/repo/extensions"
elif [ "$found" = 2 ]; then  # nothing is published yet
  mkdir -p "$site"
else
  # Starting empty would wipe what is published.
  echo "Couldn't look up the published updates." >&2
  exit 1
fi

flatpak-builder --user --force-clean --state-dir="$out/state" --repo="$site/repo" $sign \
  "$out/app" "$source/build-aux/flatpak/$id.yml"
flatpak build-update-repo $sign --title=Daypaper --default-branch=stable \
  --generate-static-deltas --prune --prune-depth=3 "$site/repo"

gpg --homedir "$gnupg" --export "$key" > "$out/key.gpg"
flatpak build-bundle --repo-url="$url/repo" --runtime-repo="$flathub" \
  --gpg-keys="$out/key.gpg" "$site/repo" "$out/daypaper.flatpak" "$id" stable
cat > "$out/daypaper.flatpakref" <<EOF
[Flatpak Ref]
Name=$id
Branch=stable
Title=Daypaper
Url=$url/repo
Homepage=https://github.com/martineick/daypaper
RuntimeRepo=$flathub
IsRuntime=false
GPGKey=$(base64 -w0 "$out/key.gpg")
EOF

cp "$out/daypaper.flatpakref" "$site/"
touch "$site/.nojekyll"
cat > "$site/index.html" <<EOF
<!DOCTYPE html>
<meta charset="utf-8">
<title>Daypaper</title>
<meta http-equiv="refresh" content="0; url=https://github.com/martineick/daypaper">
<a href="https://github.com/martineick/daypaper">Daypaper is on GitHub</a>
EOF

[ "${2:-}" = --dry-run ] && exit
# One commit without history, as old files would only pile up.
rm -rf "$site/.git"
git -C "$site" init -q -b gh-pages
git -C "$site" config user.name "$(git -C "$source" config user.name)"
git -C "$site" config user.email "$(git -C "$source" config user.email)"
git -C "$site" add -A
git -C "$site" commit -q -m "Publish $(git -C "$source" describe --tags --always)"
git -C "$site" push -q --force "$remote" gh-pages
echo "Published. Now create the release with $out/daypaper.flatpak"
