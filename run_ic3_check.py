#!/usr/bin/env python3
"""
One-shot helper to run IC3, then validate the result with aigsim (unsafe)
or certifaiger (safe).

Example:
  python3 run_ic3_check.py --model test_cases/6s281b35.aig --ic3-args "-v"
"""
from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path


def run(cmd: list[str], cwd: Path, stdin=None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        stdin=stdin,
    )


def parse_args() -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(
        description="Run IC3 then validate with aigsim (unsafe) or certifaiger (safe).",
        allow_abbrev=False,
    )
    parser.add_argument("--model", required=True, help="Path to AIG/AAG model.")
    parser.add_argument(
        "--ic3-binary",
        default="IC3ref/IC3",
        help="Path to IC3 binary (default: IC3ref/IC3).",
    )
    parser.add_argument(
        "--aigsim",
        default="third_party/aiger/aigsim",
        help="Path to aigsim binary (default: third_party/aiger/aigsim).",
    )
    parser.add_argument(
        "--certifaiger",
        default="third_party/certifaiger/bin/check",
        help="Path to certifaiger check binary (default: third_party/certifaiger/bin/check).",
    )
    parser.add_argument(
        "--output-dir",
        default=".",
        help="Directory where IC3 will dump witness/certificate (default: current dir).",
    )
    parser.add_argument(
        "--property-index",
        type=int,
        help="Property index passed to IC3 (optional).",
    )
    parser.add_argument(
        "--ic3-args",
        nargs=1,
        default=None,
        help='Extra args forwarded verbatim to IC3, e.g.: --ic3-args="-v -s -nw"',
    )
    parser.add_argument(
        "--skip-witness-check",
        action="store_true",
        help="Do not run aigsim even if IC3 reports unsafe.",
    )
    parser.add_argument(
        "--aigsim-check",
        action="store_true",
        help="Add '-c' to aigsim (silent check mode). Default is '-w' only to print the trace.",
    )
    parser.add_argument(
        "--skip-cert-check",
        action="store_true",
        help="Do not run certifaiger even if IC3 reports safe.",
    )
    parser.add_argument(
        "--cex-file",
        default="counterexample.sat",
        help="Counterexample filename (relative to output-dir).",
    )
    parser.add_argument(
        "--cert-file",
        default="certificate.aag",
        help="Certificate filename (relative to output-dir).",
    )
    return parser.parse_known_args()


def main() -> int:
    args, unknown = parse_args()
    model = Path(args.model).resolve()
    ic3_bin = Path(args.ic3_binary).resolve()
    aigsim_bin = Path(args.aigsim).resolve()
    cert_bin = Path(args.certifaiger).resolve()
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    ic3_cmd = [str(ic3_bin)]
    if args.ic3_args:
        ic3_cmd.extend(shlex.split(args.ic3_args[0]))
    if unknown:
        ic3_cmd.extend(unknown)
    if args.property_index is not None:
        ic3_cmd.append(str(args.property_index))

    print(f"[ic3] running: {' '.join(ic3_cmd)}  < {model}")
    with model.open("rb") as model_f:
        ic3_res = run(ic3_cmd, cwd=out_dir, stdin=model_f)
    if ic3_res.returncode != 0:
        # IC3 returns 1 even on normal unsafe runs; rely on stdout verdict.
        sys.stderr.write(f"[ic3] exited with {ic3_res.returncode} (continuing)\n")
        if ic3_res.stderr:
            sys.stderr.write(ic3_res.stderr)

    # IC3 prints 0 for safe, 1 for unsafe (AIGER convention).
    ic3_output_lines = ic3_res.stdout.strip().splitlines()
    if not ic3_output_lines:
        sys.stderr.write("[ic3] no output captured\n")
        return 1
    verdict_line = ic3_output_lines[-1].strip()
    print(f"[ic3] output: {verdict_line}")
    is_safe = verdict_line == "0"

    if is_safe:
        if args.skip_cert_check:
            print("[cert] skipped (user requested)")
            return 0
        cert_path = out_dir / args.cert_file
        if not cert_path.exists():
            sys.stderr.write(f"[cert] expected {cert_path} but not found\n")
            return 1
        cert_cmd = [str(cert_bin), str(model), str(cert_path)]
        print(f"[cert] running: {' '.join(cert_cmd)}")
        cert_res = run(cert_cmd, cwd=out_dir)
        sys.stdout.write(cert_res.stdout)
        sys.stderr.write(cert_res.stderr)
        if cert_res.returncode != 0:
            sys.stderr.write(f"[cert] failed with {cert_res.returncode}\n")
        return cert_res.returncode

    # unsafe case
    if args.skip_witness_check:
        print("[aigsim] skipped (user requested)")
        return 0
    cex_path = out_dir / args.cex_file
    if not cex_path.exists():
        sys.stderr.write(f"[aigsim] expected {cex_path} but not found\n")
        return 1
    aig_cmd = [str(aigsim_bin), "-w"]
    if args.aigsim_check:
        aig_cmd.append("-c")
    aig_cmd.extend([str(model), str(cex_path)])
    print(f"[aigsim] running: {' '.join(aig_cmd)}")
    aig_res = run(aig_cmd, cwd=out_dir)
    sys.stdout.write(aig_res.stdout)
    sys.stderr.write(aig_res.stderr)
    if aig_res.returncode != 0:
        sys.stderr.write(f"[aigsim] failed with {aig_res.returncode}\n")
    return aig_res.returncode


if __name__ == "__main__":
    sys.exit(main())
