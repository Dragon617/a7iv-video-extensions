#!/usr/bin/env bash
set -euo pipefail

DEV_ROOT="$HOME/android-dev"
JDK_DIR="$DEV_ROOT/jdk-21"
SDK_DIR="$DEV_ROOT/sdk"
CMDLINE_DIR="$SDK_DIR/cmdline-tools/latest"

mkdir -p "$DEV_ROOT" "$SDK_DIR/cmdline-tools"

# 1. Portable Temurin JDK 21 (no sudo needed)
if [ ! -x "$JDK_DIR/bin/java" ]; then
    echo ">>> Downloading Temurin JDK 21..."
    JDK_URL="https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jdk/hotspot/normal/eclipse"
    TMP_JDK="$DEV_ROOT/jdk21.tar.gz"
    curl -fL "$JDK_URL" -o "$TMP_JDK"
    rm -rf "$JDK_DIR"
    mkdir -p "$JDK_DIR"
    tar -xzf "$TMP_JDK" -C "$JDK_DIR" --strip-components=1
    rm -f "$TMP_JDK"
fi
export JAVA_HOME="$JDK_DIR"
export PATH="$JAVA_HOME/bin:$PATH"
echo ">>> JAVA_HOME=$JAVA_HOME"
java -version

# 2. Android SDK Command-Line Tools
if [ ! -x "$CMDLINE_DIR/bin/sdkmanager" ]; then
    echo ">>> Downloading Android cmdline-tools..."
    TMP_ZIP="$DEV_ROOT/cmdline-tools.zip"
    curl -fL "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip" -o "$TMP_ZIP"
    TMP_UNPACK="$DEV_ROOT/cmdline-unpack"
    rm -rf "$TMP_UNPACK" "$CMDLINE_DIR"
    unzip -q "$TMP_ZIP" -d "$TMP_UNPACK"
    mv "$TMP_UNPACK/cmdline-tools" "$CMDLINE_DIR"
    rm -rf "$TMP_UNPACK" "$TMP_ZIP"
fi

export ANDROID_HOME="$SDK_DIR"
export ANDROID_SDK_ROOT="$SDK_DIR"
export PATH="$CMDLINE_DIR/bin:$SDK_DIR/platform-tools:$PATH"

# 3. Install SDK platform, build-tools, NDK, CMake
echo ">>> Accepting Android SDK licenses..."
yes | sdkmanager --sdk_root="$SDK_DIR" --licenses >/dev/null 2>&1 || true

echo ">>> Installing Android SDK 35, Build-Tools 35.0.0, NDK 27.2.12479018, CMake 3.22.1..."
sdkmanager --sdk_root="$SDK_DIR" \
    "platform-tools" \
    "platforms;android-35" \
    "build-tools;35.0.0" \
    "ndk;27.2.12479018" \
    "cmake;3.22.1"

# 4. Download squashfs-tools-ng v1.3.2 source for NDK build
SQFS_DIR="$DEV_ROOT/squashfs-tools-ng-1.3.2"
if [ ! -d "$SQFS_DIR/lib/sqfs" ]; then
    echo ">>> Downloading squashfs-tools-ng v1.3.2..."
    TMP_SQFS="$DEV_ROOT/sqfs.tar.gz"
    curl -fL "https://github.com/AgentD/squashfs-tools-ng/archive/refs/tags/v1.3.2.tar.gz" -o "$TMP_SQFS"
    tar -xzf "$TMP_SQFS" -C "$DEV_ROOT"
    rm -f "$TMP_SQFS"
fi

echo ">>> WSL Android toolchain ready!"
echo "JAVA_HOME=$JDK_DIR"
echo "ANDROID_HOME=$SDK_DIR"
echo "ANDROID_NDK_HOME=$SDK_DIR/ndk/27.2.12479018"
echo "SQFS_SRC=$SQFS_DIR"
