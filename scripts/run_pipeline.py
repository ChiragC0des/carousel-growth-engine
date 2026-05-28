#!/usr/bin/env python3
"""
run_pipeline.py — Full end-to-end pipeline orchestrator.
Analyze \u2192 Generate \u2192 Verify \u2192 Publish \u2192 Learn

Usage:
    # From URL (scrapes website)
    python3 scripts/run_pipeline.py --url https://example.com

    # From Trend Jack Engine output
    python3 scripts/run_pipeline.py --input ../trend-jack-engine/output/evaluated_latest.json

    # Individual stages
    python3 scripts/run_pipeline.py --analyze-only --url https://example.com
    python3 scripts/run_pipeline.py --generate-only --input output/analysis_analysis_xxx.json
    python3 scripts/run_pipeline.py --publish-only --carousel-dir output/carousals/carousel_xxx

    # Dry run (no publishing)
    python3 scripts/run_pipeline.py --url https://example.com --dry-run
"""

import sys
import json
import logging
import argparse
import subprocess
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))
from scripts.utils import (
    setup_logging, load_env, save_json, run_id, OUTPUT_DIR,
)

logger = setup_logging("pipeline")


def run_script(script_name, args, capture=True):
    """Run a pipeline script as a subprocess."""
    cmd = [sys.executable, f"scripts/{script_name}"] + args
    logger.info(f"Running: {' '.join(cmd)}")

    result = subprocess.run(
        cmd,
        capture_output=capture,
        text=True,
        cwd=str(Path(__file__).parent.parent),
    )

    if result.returncode != 0:
        logger.error(f"Script {script_name} failed (exit {result.returncode})")
        if result.stderr:
            logger.error(f"stderr: {result.stderr[:500]}")
        if result.stdout:
            logger.error(f"stdout: {result.stdout[:500]}")
        raise RuntimeError(f"{script_name} failed with exit code {result.returncode}")

    # Last line of stdout is typically the output path
    output = result.stdout.strip()
    lines = output.split("\n")
    last_line = lines[-1] if lines else output

    logger.info(f"{script_name} output: {last_line}")
    return last_line, output


def stage_analyze(args):
    """Stage 1: Analyze (URL or JSON input)."""
    logger.info("=" * 60)
    logger.info("STAGE 1: ANALYZE")
    logger.info("=" * 60)

    if args.url:
        analyze_args = ["--url", args.url]
    elif args.input:
        analyze_args = ["--input", args.input]
    else:
        raise ValueError("Provide --url or --input for analysis")

    output_path, _ = run_script("analyzer.py", analyze_args)
    logger.info(f"Analysis saved: {output_path}")
    return output_path


def stage_generate(analysis_path, args):
    """Stage 2: Generate carousel slides."""
    logger.info("=" * 60)
    logger.info("STAGE 2: GENERATE")
    logger.info("=" * 60)

    gen_args = ["--input", analysis_path]

    if args.provider:
        gen_args += ["--provider", args.provider]

    carousel_dir, _ = run_script("slide_generator.py", gen_args)
    logger.info(f"Carousel generated: {carousel_dir}")
    return carousel_dir


def stage_verify(carousel_dir, args):
    """Stage 3: Verify slide quality."""
    logger.info("=" * 60)
    logger.info("STAGE 3: VERIFY")
    logger.info("=" * 60)

    slides_dir = Path(carousel_dir)
    slides = sorted(slides_dir.glob("slide_*.jpg"))

    if len(slides) != 6:
        raise RuntimeError(f"Expected 6 slides, found {len(slides)}")

    all_valid = True
    for i, slide_path in enumerate(slides):
        size_kb = slide_path.stat().st_size / 1024

        if size_kb < 10:
            logger.warning(f"  Slide {i+1} suspiciously small: {size_kb:.0f}KB")
            all_valid = False
        else:
            logger.info(f"  Slide {i+1}: {slide_path.name} ({size_kb:.0f}KB) OK")

    if not all_valid:
        logger.warning("Some slides failed verification — consider regenerating")

    return all_valid


def stage_publish(carousel_dir, args):
    """Stage 4: Publish to social platforms."""
    logger.info("=" * 60)
    logger.info("STAGE 4: PUBLISH")
    logger.info("=" * 60)

    platforms = args.platforms or ["tiktok", "instagram"]

    pub_args = [carousel_dir, "--platforms"] + platforms

    if args.dry_run:
        pub_args.append("--dry-run")
        logger.info("DRY RUN mode — no actual publishing")

    result_json, _ = run_script("publisher.py", pub_args)

    try:
        result = json.loads(result_json)
    except (json.JSONDecodeError, TypeError):
        result = {"raw_output": result_json}

    logger.info(f"Publish result: {json.dumps(result, indent=2)[:500]}")
    return result


def stage_learn(carousel_dir, args):
    """Stage 5: Fetch analytics and update learnings."""
    logger.info("=" * 60)
    logger.info("STAGE 5: LEARN")
    logger.info("=" * 60)

    # Skip for dry-run
    info_file = Path(carousel_dir) / "post_info.json"
    if info_file.exists():
        with open(info_file) as f:
            info = json.load(f)
        if info.get("request_id", "").startswith("dry-run"):
            logger.info("Dry run — skipping analytics fetch")
            return

    try:
        run_script(
            "analytics_learner.py",
            ["--carousel-dir", carousel_dir, "--learn"],
            capture=True,
        )
    except Exception as e:
        logger.warning(f"Analytics fetch failed (non-fatal): {e}")


def main():
    parser = argparse.ArgumentParser(
        description="Carousel Growth Engine — Full Pipeline"
    )
    parser.add_argument("--url", help="Website URL to analyze")
    parser.add_argument("--input", help="Trend Jack Engine evaluated JSON file")
    parser.add_argument("--carousel-dir", help="Existing carousel dir (publish-only mode)")

    # Stage control
    parser.add_argument("--analyze-only", action="store_true", help="Run only Stage 1")
    parser.add_argument("--generate-only", action="store_true", help="Run only Stage 2")
    parser.add_argument("--publish-only", action="store_true", help="Run only Stage 4")

    # Options
    parser.add_argument(
        "--platforms", nargs="+",
        default=["tiktok", "instagram"],
        choices=["tiktok", "instagram", "facebook", "whatsapp", "all"],
        help="Publishing platforms"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Simulate publishing without API calls"
    )
    parser.add_argument(
        "--no-learn", action="store_true",
        help="Skip the learning stage"
    )
    parser.add_argument(
        "--provider", choices=["google", "openai"],
        help="Override AI provider"
    )

    args = parser.parse_args()
    load_env()

    if "all" in args.platforms:
        args.platforms = ["tiktok", "instagram", "facebook", "whatsapp"]

    start_time = datetime.utcnow()
    logger.info(f"Pipeline started at {start_time.isoformat()}")
    logger.info(f"Platforms: {args.platforms}")

    try:
        # Stage 1: Analyze
        if args.analyze_only:
            analysis_path = stage_analyze(args)
            print(f"\nAnalysis: {analysis_path}")
            return

        # Stage 2: Generate only
        if args.generate_only:
            if not args.input:
                raise ValueError("--generate-only requires --input (analysis JSON)")
            carousel_dir = stage_generate(args.input, args)
            print(f"\nCarousel: {carousel_dir}")
            return

        # Stage 4: Publish only
        if args.publish_only:
            if not args.carousel_dir:
                raise ValueError("--publish-only requires --carousel-dir")
            result = stage_publish(args.carousel_dir, args)
            print(f"\nPublish result: {json.dumps(result, indent=2)}")
            return

        # Full pipeline
        # Stage 1
        analysis_path = stage_analyze(args)

        # Stage 2
        carousel_dir = stage_generate(analysis_path, args)

        # Stage 3
        stage_verify(carousel_dir, args)

        # Stage 4
        publish_result = stage_publish(carousel_dir, args)

        # Stage 5
        if not args.no_learn:
            stage_learn(carousel_dir, args)

        # Summary
        elapsed = (datetime.utcnow() - start_time).total_seconds()
        logger.info("=" * 60)
        logger.info("PIPELINE COMPLETE")
        logger.info(f"  Analysis:    {analysis_path}")
        logger.info(f"  Carousel:    {carousel_dir}")
        logger.info(f"  Platforms:   {args.platforms}")
        logger.info(f"  Elapsed:     {elapsed:.1f}s")
        logger.info("=" * 60)

    except Exception as e:
        elapsed = (datetime.utcnow() - start_time).total_seconds()
        logger.error(f"Pipeline failed after {elapsed:.1f}s: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
