from __future__ import annotations

import argparse
import asyncio
import signal
import sys

from vectra.cameras.android_receiver import AndroidStreamReceiver


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="VECTRA-NG motion-capture studio")
    parser.add_argument("--version", action="store_true", help="show version and exit")
    subparsers = parser.add_subparsers(dest="command")
    receiver = subparsers.add_parser("receiver", help="listen for Android camera streams")
    receiver.add_argument(
        "--host", default="0.0.0.0", help="bind address (default: all interfaces)"
    )
    receiver.add_argument("--tcp-port", type=int, default=8765, help="TCP video port")
    receiver.add_argument("--udp-port", type=int, default=5005, help="UDP telemetry port")
    receiver.add_argument(
        "--max-frame-mb", type=int, default=32, help="maximum frame payload size"
    )
    receiver.add_argument(
        "--queue-size", type=int, default=8, help="number of recent frames to buffer"
    )
    receiver.add_argument(
        "--status-interval", type=float, default=2.0, help="diagnostic interval in seconds"
    )
    return parser


async def _run_receiver(args: argparse.Namespace) -> int:
    receiver = AndroidStreamReceiver(
        host=args.host,
        tcp_port=args.tcp_port,
        udp_port=args.udp_port,
        max_frame_bytes=args.max_frame_mb * 1024 * 1024,
        queue_size=args.queue_size,
    )
    await receiver.start()
    print(f"VECTRA-NG Android receiver: TCP {args.host}:{receiver.bound_tcp_port}")
    print(f"VECTRA-NG Android telemetry: UDP {args.host}:{receiver.bound_udp_port}")
    print("Waiting for phones. Press Ctrl+C to stop.")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass
    try:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=args.status_interval)
            except TimeoutError:
                pass
            for item in receiver.device_health():
                print(
                    f"[{item.status.value:12}] {item.camera_id:20} "
                    f"reported_fps={item.fps:.1f} dropped={item.dropped_frames} "
                    f"{item.detail}"
                )
    finally:
        await receiver.close()
    return 0


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    if args.version:
        from vectra import __version__
        print(f"VECTRA-NG {__version__}")
        return 0
    if args.command == "receiver":
        if args.max_frame_mb < 1 or args.queue_size < 1 or args.status_interval <= 0:
            parser.error("frame limit, queue size, and status interval must be positive")
        try:
            return asyncio.run(_run_receiver(args))
        except KeyboardInterrupt:
            return 130
    try:
        from PySide6.QtWidgets import QApplication, QLabel, QMainWindow  # type: ignore[import-not-found]
    except ImportError:
        print(
            "VECTRA-NG core is installed. Install the desktop UI with "
            "`python -m pip install -e '.[ui]'`. "
            "For Android connectivity run `vectra-ng receiver`.",
            file=sys.stderr,
        )
        return 2
    app = QApplication(sys.argv)
    window = QMainWindow()
    window.setWindowTitle("VECTRA-NG")
    window.resize(1100, 700)
    window.setCentralWidget(QLabel(
        "VECTRA-NG\n\nFoundation build — run 'vectra-ng receiver' to accept Android camera streams."
    ))
    window.show()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
