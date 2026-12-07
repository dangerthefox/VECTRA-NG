"""Wire protocol shared by the Android camera client and VECTRA-NG receiver.

TCP frame: 4-byte VTRF magic + uint32_be(header_length) + UTF-8 JSON header + frame bytes.
The JSON header contains device_id, timestamp_ns, width, height, encoding, payload_size.
UDP telemetry: one UTF-8 JSON object per datagram with device_id and optional state/fps.
"""
