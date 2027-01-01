"""Operator controls for an already running simulation."""
import argparse
import json

from .client import SimulationClient


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["state", "stop", "estop", "reset_estop"])
    parser.add_argument("--port", type=int, default=5128)
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    if args.operation == "reset_estop" and not args.confirm:
        parser.error("Reset requires --confirm.")
    with SimulationClient(args.port) as client:
        print(json.dumps(client.request(args.operation, operator_confirmed=args.confirm), indent=2))


if __name__ == "__main__":
    main()
