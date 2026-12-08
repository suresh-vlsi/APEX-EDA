# APEX EDA v2.1.1 — STA Reliability Patch

## Changes
- Removed unsupported OpenSTA commands `report_worst_slack -max/-min` and Tcl `redirect`.
- Captures OpenSTA stdout/stderr into `sta_report.txt`.
- Separately extracts setup and hold path slack from `report_checks` output; retains WNS/TNS as OpenSTA-reported negative-slack metrics.
- Fails an STA run when OpenSTA emits Tcl `Error:` lines or the required setup/hold/WNS/TNS report sections are incomplete, even if the process exits with status 0.
- Retains Liberty operating-condition warnings for investigation; does not claim to have resolved them.

## Validation boundary
This package can be validated with unit tests and static checks in the build environment. Real OpenSTA execution against the user's SKY130 installation, and the `tt_025C_1v80` warning behavior, must be rechecked on the user's machine. No physical placement/routing or extracted-parasitic timing is claimed.
