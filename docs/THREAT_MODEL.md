# Threat model

The intended local boundary is one trusted operator on a trusted workstation. The backend, browser frontend, and enrolled fixtures use loopback. The operator controls installed binaries, filesystem permissions and environment configuration.

Protect execution authority, target credentials, SQLite records, raw artifacts, and operator credentials. Browser requests and response bytes from targets and providers are untrusted. Local web clients, unintended browser origins, malformed target responses, process interruption and duplicate submissions can cross a boundary if the server relies on browser state. A process that can read the operator's local files or memory is outside this application boundary. The app presents one operator's records, with no multi-user isolation.

Public access, untrusted local processes, compromised target binaries and distributed execution require deployment-specific isolation. Live providers are optional data sources with no execution authority.
