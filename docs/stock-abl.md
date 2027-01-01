# Optional stock ABL for PKR110

The default full OTA contains 15 Android partitions and 30 firmware partitions.
It omits ABL even if a local copy is present. The opt-in adds the unmodified
PKR110 17.0.0.101 CN01 ABL as the 31st firmware partition. Bootloader access
depends on the individual phone's authorization and firmware. A successful
test on one authorized handset does not establish compatibility elsewhere.

Use only the matching official full package. After vendor extraction, place its
unmodified `abl.img` in `vendor/oneplus/hummer/radio/`. The expected size is
278,528 bytes and SHA-256 is
`a20904c9969cf1adb4c8dd06acceff90f4d3ba249209914c273540d457146d26`.
Keep the image local. Do not use partition dumps, another model's firmware or
device-specific calibration data.

For a deliberate full build set `HUMMER_INCLUDE_STOCK_ABL=true` in the build
environment before product configuration and retain it through packaging.
Use a separate output directory. The board list feeds the vendor partition
property and target-files metadata. Regenerate these together. Check the
result with `build/tests/check_ota.py --include-stock-abl --readback` and the
usual package and target-files arguments. Verify 46 partitions, including
`RADIO/abl.img`, against the source firmware. For a normal build unset the
variable and omit the verifier option. A default package must have 45 partitions.

The option is independent of RAM diagnostics. Full OTAs carry other firmware
and `init_boot` in either mode. Offline checks alone cannot establish device
readiness or preservation of installed modifications.
