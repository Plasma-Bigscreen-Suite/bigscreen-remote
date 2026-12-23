#!/bin/sh
# Sets up the CI `ui` job's Fedora container: Qt Quick, its test runner, the D-Bus QML module the
# app's backend uses, and KDE Bigscreen UI built from the commit the suite pins (the suite's
# versions.toml; plasma-bigscreen-suite BIGSCREEN_UI_DEPENDENCIES.md), installed into the
# container's Qt. CI only: on a television the module comes from the distribution or the owner.
set -eu
commit=ef7d939b8de6485ae2a64a7bce21182cd7991df6
dnf -y -q install --setopt=install_weak_deps=False \
    cmake gcc-c++ git gettext extra-cmake-modules \
    qt6-qtbase-devel qt6-qtdeclarative-devel kf6-kirigami-devel kf6-ki18n-devel \
    kf6-kcolorscheme-devel kf6-kcoreaddons-devel kf6-kconfig-devel \
    dbus-daemon dbus-tools google-noto-sans-fonts google-noto-sans-mono-fonts \
    plasma-workspace python3-pip python3-dbus-next
src=$(mktemp -d)
# KDE's GitHub mirror: invent.kde.org answers GitHub's runners with 403.
git clone -q https://github.com/KDE/bigscreen-ui.git "$src"
git -C "$src" checkout -q "$commit"
cmake -S "$src" -B "$src/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr \
    -DBUILD_TESTING=OFF > "$src/configure.log"
cmake --build "$src/build" -j4 > "$src/build.log"
cmake --install "$src/build" > "$src/install.log"
test -f "$(qtpaths6 --query QT_INSTALL_QML 2>/dev/null || qtpaths-qt6 --query QT_INSTALL_QML)/org/kde/bigscreen/ui/qmldir"
# The settings service the integration test drives; its own dependencies are all it needs here.
python3 -m pip install -q --no-deps --break-system-packages -e .
