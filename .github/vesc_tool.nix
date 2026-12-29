# VESC Tool without the bundled motor firmware, which packages don't need.
let
  flake = builtins.getFlake "github:vedderb/vesc_tool/adcb9b911efb4b2cf4fce67c94c88b54b64342e0";
in
flake.packages.x86_64-linux.vesc-tool.overrideAttrs {
  configurePhase = ''qmake -config release "CONFIG += release_lin"'';
  buildPhase = "make -j$NIX_BUILD_CORES";
}
