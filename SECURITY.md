# Security policy

ChargeTrack is a custom Home Assistant integration maintained independently of Home Assistant.
Use the latest supported stable release; older releases do not receive separate security patches.

Report suspected vulnerabilities privately through **Security → Report a vulnerability** if the repository has private vulnerability reporting enabled. Otherwise contact the maintainer privately through their public GitHub profile before opening an issue. Do not publish exploitation details or sensitive home data in public issues.

ChargeTrack stores charging history locally in Home Assistant and uses user-selected entities. It does not collect accounts, passwords, location or analytics externally. Optional refresh uses the Home Assistant update service for configured telemetry only. WebSocket profile discovery respects entity read permissions; editing a session requires both read and control permission for that profile's history entity. Home Assistant's standard service authorization applies to the manual-finalize button.

Diagnostics are built from allow-listed booleans, statuses and counts; nevertheless review all logs and attachments before posting. No private IP addresses, tokens, exact session timestamps, costs, SOC readings or entity IDs are needed for a first report.
